import numpy as np
import pandas as pd


def generate_dataset(
    output_path: str = "throughput_data.csv", n_records: int = 1_000_000
):
    rng = np.random.default_rng(42)

    # 1M records at 1-second intervals (~11.57 days of telemetry)
    timestamps = pd.date_range(
        start="2026-01-01 00:00:00", periods=n_records, freq="1s"
    )
    t_sec = np.arange(n_records, dtype=np.float64)

    # Base throughput + slight long-term trend + daily cycle + half-day harmonic + weekly modulation + noise
    base = 10.0
    trend = 2.0 * (t_sec / n_records)
    daily_cycle = 6.0 * np.sin(2 * np.pi * t_sec / 86400.0 - np.pi / 2)
    half_day_harmonic = 1.5 * np.cos(4 * np.pi * t_sec / 86400.0)
    weekly_cycle = 1.5 * np.sin(2 * np.pi * t_sec / (7 * 86400.0))
    noise = rng.normal(0.0, 0.8, size=n_records)

    throughput_gbps = np.clip(
        base + trend + daily_cycle + half_day_harmonic + weekly_cycle + noise,
        0.5,
        None,
    )

    df = pd.DataFrame({
        "timestamp": timestamps,
        "throughput_gbps": np.round(throughput_gbps, 4),
    })

    df.to_csv(output_path, index=False)
    print(f"Saved {len(df):,} records to {output_path}")
    print(df.head())


if __name__ == "__main__":
    generate_dataset()

