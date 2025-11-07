import pandas as pd
import random
import csv
import os
from datetime import datetime
from flask import Flask, jsonify, request, render_template
from flask_cors import CORS
import re

app = Flask(__name__)
CORS(app)

# --- Helper Function ---
def clean_text_line(text):
    """Removes potential prefixes like usernames or list markers from a string."""
    if not isinstance(text, str):
        return ""
    # This regex removes patterns like "user:", "1. ", "* ", etc., from the start of the line.
    cleaned = re.sub(r'^\s*([A-Za-z0-9_]+:|@\w+\s*:|\s*[-\*\d\.]+\s*)', '', text)
    return cleaned.strip().strip('「」')

# --- Main Simulator Class ---
class TwitterSimulator:
    def __init__(self, low_stress_file, mid_stress_file, high_stress_file):
        """
        Initializes the simulator by loading tweet data from CSV files.
        """
        self.P_LOW = 0.0
        self.P_MID = 0.44
        self.P_HIGH = 0.74

        try:
            # Load low-stress tweets (wrime-ver1_converted.csv)
            self.df_low = pd.read_csv(low_stress_file, on_bad_lines='skip', engine='python')
            self.low_tweets = self.df_low['text'].dropna().tolist()
            print(f"Successfully loaded {len(self.low_tweets)} low-stress tweets from {low_stress_file}")

            # Load mid-stress tweets (all_merged.csv)
            self.df_mid = pd.read_csv(mid_stress_file, on_bad_lines='skip', engine='python')
            self.mid_tweets = self.df_mid['text'].dropna().tolist()
            print(f"Successfully loaded {len(self.mid_tweets)} mid-stress tweets from {mid_stress_file}")

            # Load high-stress tweets (output.csv)
            self.df_high = pd.read_csv(high_stress_file, on_bad_lines='skip', engine='python')
            self.high_tweets = self.df_high['text'].dropna().tolist()
            print(f"Successfully loaded {len(self.high_tweets)} high-stress tweets from {high_stress_file}")

        except FileNotFoundError as e:
            print(f"FATAL ERROR: Data file not found: {e}. Make sure all CSV files are in the same directory as app.py.")
            exit()
        except KeyError as e:
            print(f"FATAL ERROR: A required column is missing from a CSV file: {e}")
            exit()

    def _calculate_counts(self, p, n):
        """
        Calculates the number of tweets to draw from each category to achieve the target probability 'p'.
        Uses a mix of low/mid or mid/high stress tweets based on the target value.
        """
        n_low, n_mid, n_high = 0, 0, 0
        
        if p <= self.P_MID:
            # Mix of low and mid stress tweets
            n_high = 0
            # Equation: (n_mid * P_MID) / n = p  => n_mid = (p * n) / P_MID
            n_mid = round(n * p / self.P_MID) if self.P_MID > 0 else 0
            n_low = n - n_mid
        else:
            # Mix of mid and high stress tweets
            n_low = 0
            # Equation: (n_mid * P_MID + n_high * P_HIGH) / n = p
            # With n_mid = n - n_high, we solve for n_high
            n_high = round(n * (p - self.P_MID) / (self.P_HIGH - self.P_MID))
            n_mid = n - n_high

        # Ensure counts are non-negative and sum up correctly
        n_low, n_mid, n_high = max(0, n_low), max(0, n_mid), max(0, n_high)
        
        # Adjust for rounding errors to maintain the total count
        current_total = n_low + n_mid + n_high
        if current_total < n:
            n_low += (n - current_total)
        elif current_total > n:
            if n_low > 0:
                n_low -= (current_total - n)
            else:
                n_mid -= (current_total - n)

        return int(n_low), int(n_mid), int(n_high)

    def create_timeline(self, target_probability, total_tweets=100):
        """
        Generates a timeline of tweets with a specific stress density.
        """
        n_low, n_mid, n_high = self._calculate_counts(target_probability, total_tweets)
        
        print(f"\nGenerating timeline with target stress {target_probability:.2f}:")
        print(f"  Low stress (0.00): {n_low} tweets")
        print(f"  Mid stress (0.44): {n_mid} tweets")
        print(f"  High stress (0.74): {n_high} tweets")

        # Get random samples from each category (with replacement to allow for infinite scrolling)
        low_samples = random.choices(self.low_tweets, k=n_low)
        mid_samples = random.choices(self.mid_tweets, k=n_mid)
        high_samples = random.choices(self.high_tweets, k=n_high)

        # Format into the desired dictionary structure
        timeline = []
        timeline.extend([{'text': clean_text_line(t), 'source': 'Low Stress', 'stress': self.P_LOW} for t in low_samples])
        timeline.extend([{'text': clean_text_line(t), 'source': 'Mid Stress', 'stress': self.P_MID} for t in mid_samples])
        timeline.extend([{'text': clean_text_line(t), 'source': 'High Stress', 'stress': self.P_HIGH} for t in high_samples])

        random.shuffle(timeline)

        # Calculate the actual achieved probability for verification
        actual_stress_points = sum(t['stress'] for t in timeline)
        actual_prob = actual_stress_points / len(timeline) if timeline else 0
        
        print(f"Timeline generation complete. Actual probability: {actual_prob:.4f}")
        return timeline, actual_prob

# --- Flask App Setup ---
simulator = TwitterSimulator(
    low_stress_file='wrime-ver1_converted.csv',
    mid_stress_file='all_merged.csv',
    high_stress_file='output.csv'
)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/timeline', methods=['GET'])
def get_timeline():
    try:
        # Get probability from request arguments, default to 0.25 (25%)
        probability_percent = float(request.args.get('probability', '25'))
        
        # Convert percentage (0-100) to a probability value (0.0-1.0)
        target_probability = probability_percent / 100.0

        timeline, actual_prob = simulator.create_timeline(target_probability=target_probability, total_tweets=100)
        
        return jsonify({
            'success': True, 
            'timeline': timeline, 
            'target_probability': target_probability, 
            'actual_probability': actual_prob
        })
    except Exception as e:
        print(f"APIエラー: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

# --- Survey Saving Endpoint ---
@app.route('/api/save_survey', methods=['POST'])
def save_survey():
    data = request.get_json()
    try:
        filename = "survey_results.csv"
        file_exists = os.path.isfile(filename)
        
        with open(filename, 'a', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(['session_id', 'target_probability', 'actual_probability', 'survey_interval_min', 'stress_level_vas', 'timestamp'])
            
            writer.writerow([
                data.get('sessionId'), 
                data.get('targetProbability'), 
                data.get('actualProbability'), 
                data.get('interval'), 
                data.get('stressLevel'), 
                datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            ])
        
        print(f"アンケート結果を保存しました: {data}")
        return jsonify({'success': True, 'message': 'Result saved.'})
    except Exception as e:
        print(f"アンケート保存エラー: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500

if __name__ == '__main__':
    app.run(debug=True, port=5000)