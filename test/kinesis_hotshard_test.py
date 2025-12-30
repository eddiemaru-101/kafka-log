import json
import time
import boto3
from datetime import datetime, timezone, timedelta
from botocore.exceptions import ClientError

# ========== 설정 ==========
KINESIS_STREAM_NAME = "user-logs-stream"
KINESIS_REGION = "ap-northeast-2"
AWS_PROFILE = "team"
PARTITION_KEY_PARAMETER = "/kinesis/partition-key"

# MPS (Messages Per Second) 설정
TARGET_MPS = 10  # 초당 10개 (0이면 무제한)

# 서울 시간대 (KST = UTC+9)
KST = timezone(timedelta(hours=9))

# ========== AWS 클라이언트 초기화 ==========
session = boto3.Session(profile_name=AWS_PROFILE)
kinesis_client = session.client('kinesis', region_name=KINESIS_REGION)
ssm_client = session.client('ssm', region_name=KINESIS_REGION)

# ========== Parameter Store에서 파티션 키 필드 가져오기 ==========
def get_partition_key_field():
    try:
        response = ssm_client.get_parameter(Name=PARTITION_KEY_PARAMETER)
        partition_key_field = response['Parameter']['Value'].strip()
        #print(f"✅ Parameter Store에서 파티션 키 필드 가져오기 성공: {partition_key_field}")
        return partition_key_field
    except ClientError as e:
        print(f"⚠️  Parameter Store 조회 실패: {e}. 기본값(user_id) 사용")
        return "user_id"

# ========== 파티션 키 생성 ==========
def get_partition_key(log_event, partition_key_field):
    partition_value = log_event.get(partition_key_field)
    if partition_value is None:
        return "default"
    return str(partition_value)

# ========== Kinesis로 전송 ==========
def send_to_kinesis(log_event, partition_key):
    try:
        data = json.dumps(log_event, ensure_ascii=False).encode('utf-8')
        
        response = kinesis_client.put_record(
            StreamName=KINESIS_STREAM_NAME,
            Data=data,
            PartitionKey=partition_key
        )
        
        print(f"✅ 전송 성공: ShardId={response['ShardId']}, PartitionKey={partition_key}")
        return True
    except ClientError as e:
        print(f"❌ 전송 실패: {e}")
        return False

# ========== 메인 ==========
def main():
    print("=" * 80)
    print("🚀 Kinesis 테스트 시작")
    print("=" * 80)

    print(f"📌 Partition Key Parameter: {PARTITION_KEY_PARAMETER} (매 전송마다 조회)")
    print(f"📌 Target MPS: {TARGET_MPS if TARGET_MPS > 0 else '무제한'}")
    print(f"📌 시간대: 서울(KST, UTC+9)")
    print(f"⚠️  종료하려면 Ctrl+C를 누르세요\n")

    # MPS 제어용
    interval = 1.0 / TARGET_MPS if TARGET_MPS > 0 else 0

    count = 0
    start_time = time.time()

    try:
        while True:
            # 서울 시간으로 로그 생성 (KST)
            kst_now = datetime.now(KST)
            timestamp_str = kst_now.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "+09:00"

            log_event = {
                "timestamp": timestamp_str,
                "user_id": 283001,
                "event_category": 2,
                "event_type": 3,
                "detail": {
                    "platform": 3,
                    "contents_id": "movie_100157",
                    "contents_type": 2
                }
            }

            # 매 전송마다 Parameter Store에서 최신 파티션 키 필드 가져오기
            partition_key_field = get_partition_key_field()

            # 파티션 키 생성
            partition_key = get_partition_key(log_event, partition_key_field)

            # Kinesis로 전송
            if send_to_kinesis(log_event, partition_key):
                count += 1
            
            # 진행 상황 출력 (100개마다)
            if count % 100 == 0:
                elapsed = time.time() - start_time
                current_mps = count / elapsed if elapsed > 0 else 0
                print(f"📊 전송 완료: {count}개 | 경과: {elapsed:.1f}초 | MPS: {current_mps:.1f}")
            
            # MPS 제어
            if interval > 0:
                time.sleep(interval)
    
    except KeyboardInterrupt:
        print("\n\n⏹️  종료 요청")
        elapsed = time.time() - start_time
        print(f"\n✅ 테스트 완료!")
        print(f"   총 전송: {count}개")
        print(f"   소요 시간: {elapsed:.1f}초")
        if elapsed > 0:
            print(f"   평균 MPS: {count / elapsed:.1f}")

if __name__ == "__main__":
    main()