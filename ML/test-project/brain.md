# About

So, I am new to Machine Learning and I am starting. I have seen some videos in youtube and saw a few mathematical equations to have a basic understanding.

Now I want to test some of these modelings. I understand that I need a couple of libraries to train a model. So, this is my plan:

- I have pyenv available in my machine. You can create another venv as ml-venv outside this project folder (ML/) and install the libraries there. - then create a .csv dataset of timestamp vs throughput in gbps with 1M records.
- use 80% of the data to train the model and 20% for prediction
- create a .ipnyb file here to do the coding. I have jupyter notebook availavle here so I will see it

The task is long so I guess we have to go step by step. Lets start with first phase:

## Creating the venv

1. **Create the virtual environment** outside the project folder (`ML/ml-venv`):

   ```bash
   python3 -m venv /home/chafi/postgrade-research/ML/ml-venv
   ```

2. **Upgrade `pip`** inside the virtual environment:

   ```bash
   /home/chafi/postgrade-research/ML/ml-venv/bin/pip install --upgrade pip
   ```

3. **Install core Machine Learning and Jupyter libraries**:
   - `numpy`: Numerical arrays and mathematical operations
   - `pandas`: Data manipulation and `.csv` dataset handling
   - `scikit-learn`: Machine Learning algorithms (training, splitting, evaluation)
   - `matplotlib`: Data visualization and plotting
   - `ipykernel`: Jupyter Notebook kernel support

   ```bash
   /home/chafi/postgrade-research/ML/ml-venv/bin/pip install numpy pandas scikit-learn matplotlib ipykernel
   ```

4. **Register the virtual environment as a Jupyter kernel** so it can be selected in `.ipynb` notebooks:

   ```bash
   /home/chafi/postgrade-research/ML/ml-venv/bin/python -m ipykernel install --user --name=ml-venv --display-name="Python (ml-venv)"
   ```

5. **Activate the environment** (when working in the terminal):

   ```bash
   source /home/chafi/postgrade-research/ML/ml-venv/bin/activate
   ```

## Creating the dataset

1. **Create the dataset generator script** (`generate_dataset.py`):
   We generate `1,000,000` records of network telemetry at 1-second intervals (~11.57 days of continuous traffic) with two columns: `timestamp` and `throughput_gbps`.

   To make the data realistic and learnable by Machine Learning models, the throughput is modeled as a combination of:
   - **Base traffic**: $10.0\text{ Gbps}$
   - **Linear upward trend**: $+2.0\text{ Gbps}$ gradual growth over the 1M records
   - **Daily (24h) cycle**: Sinusoidal peak during daytime and trough at night
   - **Half-day (12h) harmonic**: Secondary peak/dip pattern within the day
   - **Weekly (7-day) modulation**: Variation across days of the week
   - **Gaussian noise**: Random fluctuations ($\sigma = 0.8\text{ Gbps}$)

2. **Run the generator script using `ml-venv`**:

   ```bash
   /home/chafi/postgrade-research/ML/ml-venv/bin/python generate_dataset.py
   ```

3. **Verify the generated `.csv` file** (`throughput_data.csv`):
   - **Location**: `/home/chafi/postgrade-research/ML/test-project/throughput_data.csv`
   - **Size**: ~27 MB (`1,000,001` lines including the header)
   - **Columns**: `timestamp`, `throughput_gbps`

   ```bash
   wc -l throughput_data.csv
   head -n 5 throughput_data.csv
   ```

## Model Training

### 1. Understanding the Problem (Supervised Regression)

Our goal is to predict a continuous numerical value (`throughput_gbps`, denoted as $y$) given a `timestamp`. In Machine Learning, predicting a continuous number is called **Regression**.

### 2. Feature Engineering (Turning Timestamps into Math)

A Machine Learning model cannot directly understand a raw string like `"2026-01-01 00:00:05"`. Furthermore, if we only pass a single number like "seconds since start" ($t$) into a standard linear equation ($y = w \cdot t + b$), the model will only draw a straight line and completely miss the daily and weekly waves!

To allow our model to learn both the **growth trend** and the **repeating cycles**, we extract numerical **features** ($X$) from each timestamp:

1. `t_sec`: Seconds elapsed since the start (captures the long-term linear trend).
2. **Cyclical Daily Features** ($\sin$ and $\cos$ of time-of-day, period = $86,400\text{ s}$):
   - $\sin\left(\frac{2\pi \cdot t}{86400}\right)$ and $\cos\left(\frac{2\pi \cdot t}{86400}\right)$
   - *Why sine and cosine?* Because `23:59:59` and `00:00:00` are right next to each other in time, and circular functions ($\sin/\cos$) smoothly wrap around midnight without a sudden jump from 23 to 0.
3. **Half-Day Harmonic Features** (period = $43,200\text{ s}$):
   - $\sin\left(\frac{4\pi \cdot t}{86400}\right)$ and $\cos\left(\frac{4\pi \cdot t}{86400}\right)$
4. **Cyclical Weekly Features** (period = $7 \times 86,400\text{ s}$):
   - $\sin\left(\frac{2\pi \cdot t}{604800}\right)$ and $\cos\left(\frac{2\pi \cdot t}{604800}\right)$

---

### 3. Splitting the Dataset (80% Train / 20% Test)

We have $N = 1,000,000$ records:

- **Training Set (80% = 800,000 records)**: Used by the algorithm to learn the internal parameters (weights).
- **Test / Prediction Set (20% = 200,000 records)**: Held back completely during training. We feed the timestamps of this 20% into the trained model to predict throughput and compare against the actual values.

> **Note on Splitting**: In the notebook, we can test both a **chronological split** (first 800,000 seconds to train, last 200,000 seconds to forecast future traffic) and a **random split** (`train_test_split(test_size=0.2, random_state=42)`).

---

### 4. The Algorithms We Will Test

#### Algorithm A: Multiple Linear Regression (Ordinary Least Squares)

Even though traffic has curvy waves, once we provide the $\sin$ and $\cos$ features ($x_1, x_2, \dots, x_k$), the model only needs to find the best weight ($w_j$) for each feature and a bias/intercept ($b$):

$$\hat{y} = b + w_1 x_1 + w_2 x_2 + \dots + w_k x_k$$

- **How it learns (Loss Function)**: It minimizes the **Mean Squared Error (MSE)**—the average squared distance between the real throughput $y_i$ and predicted throughput $\hat{y}_i$:
  $$\text{MSE} = \frac{1}{N_{\text{train}}} \sum_{i=1}^{N_{\text{train}}} (y_i - \hat{y}_i)^2$$
- **Why start here?** It directly connects to the mathematical equations you saw in videos ($Y = XW + b$), trains in less than 1 second on 800,000 rows, and recovers the exact underlying weights of our signal!

#### Algorithm B: HistGradientBoostingRegressor (Tree-Based Ensemble ML)

What if we *didn't* manually compute $\sin$ and $\cos$ waves, and instead just gave the model calendar numbers like `hour_of_day` (0–23), `minute` (0–59), `day_of_week` (0–6), and `t_sec`?

- A decision tree splits data using `if/else` thresholds (e.g., *Is hour > 8 and hour < 20?*).
- **Gradient Boosting** builds hundreds of small decision trees sequentially, where each new tree learns to fix the prediction errors (residuals) of the previous trees:
  $$\hat{y}^{(m)} = \hat{y}^{(m-1)} + \eta \cdot h_m(X)$$
  *(where $h_m(X)$ is the new tree and $\eta$ is the learning rate).*
- `HistGradientBoostingRegressor` in `scikit-learn` (inspired by LightGBM) bins continuous data into histograms, making it fast enough to train on **800,000 rows** in just a few seconds.

---

### 5. Evaluating the Predictions (Metrics)

After predicting on the **20% test set** ($200,000$ records), we measure accuracy using three standard metrics:

1. **MAE (Mean Absolute Error)**: Average error in Gbps.
   $$\text{MAE} = \frac{1}{N_{\text{test}}} \sum_{i=1}^{N_{\text{test}}} |y_i - \hat{y}_i|$$
2. **RMSE (Root Mean Squared Error)**: Penalizes large errors more heavily; should be close to the irreducible Gaussian noise ($\sigma = 0.8\text{ Gbps}$) we added when creating the dataset!
   $$\text{RMSE} = \sqrt{\frac{1}{N_{\text{test}}} \sum_{i=1}^{N_{\text{test}}} (y_i - \hat{y}_i)^2}$$
3. **$R^2$ Score (Coefficient of Determination)**: Measures how much of the variance in throughput our model explains ($1.0$ is perfect, $0.0$ is guessing the average). Since our dataset has random noise ($\sigma = 0.8$), the theoretical best $R^2$ is around $\approx 0.96$.

---

### 6. Step-by-Step Plan for the Jupyter Notebook (`throughput_ml.ipynb`)

1. **Cell 1 – Imports & Setup**: Load `numpy`, `pandas`, `matplotlib`, and `scikit-learn` modules.
2. **Cell 2 – Load & Inspect Data**: Read `throughput_data.csv` (1M rows), convert `timestamp` to datetime, and print summary statistics.
3. **Cell 3 – Exploratory Visualization**: Plot a slice of the traffic (e.g., first 3 days and full 11.5 days resampled) to see the daily/weekly cycles and noise visually.
4. **Cell 4 – Feature Engineering & 80/20 Split**: Extract the time features and split into `800,000` training rows and `200,000` test rows.
5. **Cell 5 – Train & Predict (Linear Regression)**: Fit the model on the 80% training data, inspect the learned weights ($w$ and $b$), and predict the 20% test data.
6. **Cell 6 – Train & Predict (Gradient Boosted Trees)**: Train `HistGradientBoostingRegressor` and compare its predictions.
7. **Cell 7 – Evaluation & Visual Comparison**: Compute MAE, RMSE, and $R^2$, and plot **Actual vs. Predicted Throughput** on the 20% test set.
