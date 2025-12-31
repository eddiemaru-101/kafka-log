"""
타임스탬프 생성 테스트

목적: generate_timestamps_for_day()가 24시간 전체를 생성하는지 확인
"""
import sys
import os
# 프로젝트 루트 디렉토리를 Python 경로에 추가
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import toml
from src.date_generator import LogDateGenerator
from collections import Counter


def test_timestamp_generation():
    """
    타임스탬프 생성 테스트
    """
    # Config 로드 (프로젝트 루트 기준 절대 경로 사용)
    project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    config_path = os.path.join(project_root, "config", "config.toml")
    config = toml.load(config_path)

    # DateGenerator 초기화
    date_generator = LogDateGenerator(config)

    # 테스트 파라미터
    target_date = "2025-12-01"
    daily_total_logs = config["date_generator"]["daily_total_logs"]
    total_logs = daily_total_logs

    print("=" * 80)
    print("🧪 타임스탬프 생성 테스트")
    print("=" * 80)
    print(f"대상 날짜: {target_date}")
    print(f"총 로그 수: {total_logs:,}개")
    print()

    # 타임스탬프 생성
    timestamps = date_generator.generate_timestamps_for_day(target_date, total_logs)

    # 시간대별 분포 계산
    hour_distribution = Counter()
    for ts in timestamps:
        hour_distribution[ts.hour] += 1

    # 결과 출력
    print("📊 시간대별 로그 분포:")
    print("-" * 80)
    print(f"{'시간대':>6} | {'로그 수':>10} | {'비율':>8} | {'그래프'}")
    print("-" * 80)

    for hour in range(24):
        count = hour_distribution.get(hour, 0)
        percentage = (count / total_logs * 100) if total_logs > 0 else 0
        bar = "█" * int(percentage)
        print(f"{hour:02d}시 | {count:>10,} | {percentage:>7.2f}% | {bar}")

    print("-" * 80)
    print(f"총계: {sum(hour_distribution.values()):,}개")
    print()

    # 누락된 시간대 확인
    missing_hours = [h for h in range(24) if hour_distribution.get(h, 0) == 0]
    if missing_hours:
        print(f"⚠️  누락된 시간대: {missing_hours}")
    else:
        print(f"✅ 모든 시간대(0-23시) 로그 생성 확인")

    print()

    # hour_weights 확인
    print("🔍 시간대별 가중치 확인:")
    print("-" * 80)
    hour_weights = date_generator._load_hour_weights()

    for hour in range(24):
        weight = hour_weights[hour]
        expected_count = int(total_logs * weight)
        actual_count = hour_distribution.get(hour, 0)
        diff = actual_count - expected_count
        print(f"{hour:02d}시 | 가중치: {weight:.5f} | 예상: {expected_count:>6,} | 실제: {actual_count:>6,} | 차이: {diff:>+6,}")

    print("=" * 80)


if __name__ == "__main__":
    test_timestamp_generation()
