import time
import toml
from datetime import datetime
from multiprocessing import Process, cpu_count, Queue

from src.db_client import DBClient
from src.date_generator import LogDateGenerator
from src.user_selector import UserSelector
from src.user_controller import UserEventController
from src.log_contents import LogContents
from src.log_sink import LogSink


def main():
    """
    로그 생성 오케스트레이터 V2

    아키텍처 (01-log_gen_guide.md 기반):
    - DBClient: 모든 DB 작업 (유저/콘텐츠/구독 CRUD)
    - DateGenerator: 타임스탬프 생성
    - UserSelector: 유저 선정 및 상태 관리
    - UserEventController: 유저 상태 → 로그 타입 결정 & 상태 전이
    - LogContents: 로그 타입별 실제 내용 생성
    - LogSink: 최종 출력 (S3/로컬/Kafka)
    """

    print("=" * 80)
    print("🚀 로그 생성기 V2 시작")
    print("=" * 80)

    # ========== 1. Config 로딩 ==========
    config = toml.load("config/config.toml")
    print(f"\n✅ Config 로딩 완료")


    # ========== 2. 모듈 초기화 ==========
    print("\n📦 모듈 초기화 중...\n")

    db_client = DBClient(config)
    db_client.load_contents_cache()  # 콘텐츠 캐시 로드
    print("✅ DB Client 초기화 완료")

    date_generator = LogDateGenerator(config)
    user_selector = UserSelector(config, db_client, date_generator)
    user_event_controller = UserEventController(config)
    log_contents = LogContents(config, db_client)
    log_sink = LogSink(config)

    print("✅ 모든 모듈 초기화 완료")


    # ========== 3. 실행 모드 확인 ==========
    generation_mode = config["global"].get("generation_mode", "batch")

    print(f"\n⚙️  실행 모드: {generation_mode}")


    if generation_mode == "batch":
        # ========== 4. Batch 모드 실행 ==========
        run_batch_mode(
            config=config,
            date_generator=date_generator,
            user_selector=user_selector,
            user_event_controller=user_event_controller,
            log_contents=log_contents,
            log_sink=log_sink
        )

    elif generation_mode == "batch-multiprocess":
        # ========== 4-2. Batch Multiprocess 모드 실행 ==========
        run_batch_multiprocess_mode(config)
        # 멀티프로세스는 자체적으로 모듈을 초기화하므로 여기서는 종료 처리만 수행
        print("\n" + "=" * 80)
        print("✅ 로그 생성기 종료")
        print("=" * 80)
        return  # 종료 처리 스킵

    elif generation_mode in ["streaming-single", "streaming-batch"]:
        # ========== 5. Streaming 모드 실행 ==========
        run_streaming_mode(
            config=config,
            date_generator=date_generator,
            user_selector=user_selector,
            user_event_controller=user_event_controller,
            log_contents=log_contents,
            log_sink=log_sink
        )

    else:
        raise ValueError(f"❌ 지원하지 않는 generation_mode: {generation_mode}")


    # ========== 6. 종료 처리 ==========
    print("\n🔄 최종 flush 및 리소스 정리 중...")
    log_sink.close()
    db_client.close()

    print("\n" + "=" * 80)
    print("✅ 로그 생성기 종료")
    print("=" * 80)


def run_batch_mode(
    config: dict,
    date_generator: 'LogDateGenerator',
    user_selector: 'UserSelector',
    user_event_controller: 'UserEventController',
    log_contents: 'LogContents',
    log_sink: 'LogSink'
):
    """
    Batch 모드 실행

    실행 흐름:
    1. DateGenerator: 월별 타임스탬프 생성
    2. 각 타임스탬프마다:
       - UserSelector: 유저 선택 (신규/기존) + 현재 상태 확인
       - UserEventController: 상태 기반 다음 액션(로그 타입) 결정 + 상태 전이
       - LogContents: 해당 로그 타입의 실제 내용 생성 (DB 조회 포함)
       - LogSink: 로그 출력 (MPS 제어 포함)
    """
    target_months = config["global"]["target_months"]

    # DAU 및 1인당 로그 발생 수
    dau = config["date_generator"]["dau"]
    logs_per_user_per_day = config["date_generator"]["logs_per_user_per_day"]

    for month in target_months:
        print("\n" + "=" * 80)
        print(f"📅 {month} 로그 생성 시작")
        print("=" * 80 + "\n")

        # 총 로그 개수 계산
        total_logs = date_generator.calculate_total_logs(
            target_month=month,
            dau=dau,
            logs_per_user_per_day=logs_per_user_per_day
        )

        print(f"📊 총 로그 개수: {total_logs:,}")
        print(f"👥 DAU: {dau:,}")
        print(f"📈 1인당 일일 로그: {logs_per_user_per_day}개\n")

        # ===== 실행 =====
        log_count = 0
        start_time = time.time()

        # Stage 1: 타임스탬프 생성
        timestamps = date_generator.generate_timestamps(month, total_logs)

        # Stage 2-5: 각 타임스탬프 처리(1개월기준의 타임스템프가 시간 순서대로 송출)
        for timestamp in timestamps:
            # Stage 2: 유저 선택 (신규/기존 + 현재 상태)
            user, current_state = user_selector.select_user(timestamp)

            # Stage 3: 상태 기반 다음 액션 결정 + 상태 전이
            # (user_controller가 첫 로그인 시 access-in을 자동으로 반환)
            event_type, next_state, additional_data = user_event_controller.select_event(
                user=user,
                current_state=current_state,
                timestamp=timestamp
            )

            # Stage 4: 로그 내용 생성 (DB 조회 포함)
            log_event = log_contents.generate(
                user=user,
                event_type=event_type,
                timestamp=timestamp,
                additional_data=additional_data
            )

            # 상태 업데이트
            user_selector.update_user_state(user, next_state)

            # Stage 5: 로그 출력
            if log_event:
                # log_event가 튜플인 경우 (contents-start 패턴: (로그 리스트, 패턴 종료 시간))
                if isinstance(log_event, tuple):
                    logs, pattern_end_time = log_event
                    # 유저를 패턴 종료 시간까지 차단
                    user.blocked_until = pattern_end_time
                    for single_log in logs:
                        log_sink.write(single_log)
                        log_count += 1
                # log_event가 리스트인 경우 (하위 호환성 유지)
                elif isinstance(log_event, list):
                    for single_log in log_event:
                        log_sink.write(single_log)
                        log_count += 1
                # 일반 로그
                else:
                    log_sink.write(log_event)
                    log_count += 1

            # 진행 상황 출력
            if log_count % 1000 == 0:
                elapsed = time.time() - start_time
                progress = (log_count / total_logs) * 100
                current_mps = log_count / elapsed if elapsed > 0 else 0
                print(f"   진행: {log_count:,}/{total_logs:,} ({progress:.2f}%) | "
                      f"경과: {elapsed:.1f}초 | MPS: {current_mps:.1f}")

        # 월별 완료
        total_elapsed = time.time() - start_time
        print(f"\n✅ {month} 로그 생성 완료!")
        print(f"   총 로그: {log_count:,}개")
        print(f"   목표: {total_logs:,}개")
        print(f"   달성률: {(log_count / total_logs * 100):.2f}%")
        print(f"   소요 시간: {total_elapsed:.1f}초")
        if total_elapsed > 0:
            print(f"   평균 MPS: {log_count / total_elapsed:.1f}")




def run_batch_multiprocess_mode(config: dict):
    """
    Batch Multiprocess 모드 실행

    각 일(day)별로 프로세스를 생성하여 병렬로 로그 생성
    - 1일 = 1 프로세스
    - 동시 실행 프로세스 수는 CPU 코어 수 기반 제어
    """
    import calendar
    from datetime import datetime

    # Config 파일 경로 (멀티프로세스에서는 객체 전달 불가, 경로만 전달)
    config_path = "config/config.toml"

    max_workers = config["global"].get("max_workers", cpu_count())

    print(f"\n🔥 Batch Multiprocess 모드")
    print(f"   최대 동시 프로세스: {max_workers}개")
    print(f"   CPU 코어 수: {cpu_count()}개\n")

    total_start_time = time.time()

    # 프로세스 간 로그 수 집계용 Queue
    log_count_queue = Queue()

    # target_dates가 있으면 우선 사용, 없으면 target_months 사용
    target_dates = config["global"].get("target_dates", [])

    if target_dates:
        # 일별 지정 모드
        print("\n" + "=" * 80)
        print(f"📅 일별 지정 모드: {len(target_dates)}일 생성")
        print("=" * 80 + "\n")

        print(f"📊 총 {len(target_dates)}일")
        print(f"   병렬 처리: 최대 {max_workers}개 프로세스 동시 실행\n")

        # 프로세스 풀 관리
        active_processes = []
        completed_days = 0

        for target_date in target_dates:
            # 최대 프로세스 수 대기
            while len(active_processes) >= max_workers:
                # 완료된 프로세스 제거
                for proc in active_processes[:]:
                    if not proc.is_alive():
                        proc.join()
                        active_processes.remove(proc)
                        completed_days += 1
                        print(f"   ✅ 완료: {completed_days}/{len(target_dates)}일")

                time.sleep(0.1)  # CPU 사용률 감소

            # 새 프로세스 시작
            process = Process(
                target=process_single_day,
                args=(config_path, target_date, log_count_queue)
            )
            process.start()
            active_processes.append(process)
            print(f"   🚀 시작: {target_date} (프로세스 {len(active_processes)}/{max_workers})")

        # 남은 프로세스 모두 완료 대기
        for proc in active_processes:
            proc.join()
            completed_days += 1
            print(f"   ✅ 완료: {completed_days}/{len(target_dates)}일")

        print(f"\n✅ 일별 로그 생성 완료!")

    else:
        # 월별 지정 모드 (기존 로직)
        target_months = config["global"]["target_months"]

        for month in target_months:
            print("\n" + "=" * 80)
            print(f"📅 {month} 로그 생성 시작 (멀티프로세스)")
            print("=" * 80 + "\n")

            # 해당 월의 일수 계산
            year, month_num = map(int, month.split('-'))
            days_in_month = calendar.monthrange(year, month_num)[1]

            print(f"📊 총 {days_in_month}일")
            print(f"   병렬 처리: 최대 {max_workers}개 프로세스 동시 실행\n")

            # 일별 작업 목록
            day_tasks = [(year, month_num, day) for day in range(1, days_in_month + 1)]

            # 프로세스 풀 관리 (max_workers 개수만큼만 동시 실행)
            active_processes = []
            completed_days = 0

            for year_val, month_val, day_val in day_tasks:
                # 최대 프로세스 수 대기
                while len(active_processes) >= max_workers:
                    # 완료된 프로세스 제거
                    for proc in active_processes[:]:
                        if not proc.is_alive():
                            proc.join()
                            active_processes.remove(proc)
                            completed_days += 1
                            print(f"   ✅ 완료: {completed_days}/{days_in_month}일")

                    time.sleep(0.1)  # CPU 사용률 감소

                # 새 프로세스 시작
                target_date = f"{year_val}-{month_val:02d}-{day_val:02d}"
                process = Process(
                    target=process_single_day,
                    args=(config_path, target_date, log_count_queue)  # Queue 추가
                )
                process.start()
                active_processes.append(process)
                print(f"   🚀 시작: {target_date} (프로세스 {len(active_processes)}/{max_workers})")

            # 남은 프로세스 모두 완료 대기
            for proc in active_processes:
                proc.join()
                completed_days += 1
                print(f"   ✅ 완료: {completed_days}/{days_in_month}일")

            print(f"\n✅ {month} 로그 생성 완료!")

    total_elapsed = time.time() - total_start_time

    # Queue에서 모든 로그 수 집계
    total_logs_generated = 0
    while not log_count_queue.empty():
        total_logs_generated += log_count_queue.get()

    print(f"\n⏱️  전체 소요 시간: {total_elapsed:.1f}초")
    print(f"📊 전체 생성 로그 수: {total_logs_generated:,}개")


def process_single_day(config_path: str, target_date: str, log_count_queue=None):
    """
    단일 일자의 로그 생성 (프로세스별 실행)

    Args:
        config_path: config 파일 경로 (Windows 멀티프로세싱에서 config 객체는 pickle 불가능하므로 경로로 전달)
        target_date: 대상 날짜 (YYYY-MM-DD)
        log_count_queue: 로그 수 집계용 Queue (optional)
    """
    # 각 프로세스에서 독립적으로 config 로드 (pickle 이슈 해결)
    config = toml.load(config_path)

    # 프로세스별로 독립적인 모듈 초기화
    db_client = DBClient(config)
    db_client.load_contents_cache()

    date_generator = LogDateGenerator(config)
    user_selector = UserSelector(config, db_client, date_generator)
    user_event_controller = UserEventController(config)
    log_contents = LogContents(config, db_client)
    log_sink = LogSink(config)

    # DAU 및 1인당 로그 발생 수
    # 해당 일자의 총 로그 개수 (고정값)
    daily_total_logs = config["date_generator"]["daily_total_logs"]

    # 해당 일자의 타임스탬프 생성
    year, month, day = map(int, target_date.split('-'))
    start_datetime = datetime(year, month, day, 0, 0, 0)
    end_datetime = datetime(year, month, day, 23, 59, 59)

    # 타임스탬프 생성 (해당 일자만)
    timestamps = date_generator.generate_timestamps_for_day(target_date, daily_total_logs)

    log_count = 0

    # 각 타임스탬프 처리
    for timestamp in timestamps:
        # Stage 2: 유저 선택
        user, current_state = user_selector.select_user(timestamp)

        # Stage 3: 상태 기반 다음 액션 결정
        event_type, next_state, additional_data = user_event_controller.select_event(
            user=user,
            current_state=current_state,
            timestamp=timestamp
        )

        # Stage 4: 로그 내용 생성
        log_event = log_contents.generate(
            user=user,
            event_type=event_type,
            timestamp=timestamp,
            additional_data=additional_data
        )

        # 상태 업데이트
        user_selector.update_user_state(user, next_state)

        # Stage 5: 로그 출력
        if log_event:
            if isinstance(log_event, tuple):
                logs, pattern_end_time = log_event
                user.blocked_until = pattern_end_time
                for single_log in logs:
                    log_sink.write(single_log)
                    log_count += 1
            elif isinstance(log_event, list):
                for single_log in log_event:
                    log_sink.write(single_log)
                    log_count += 1
            else:
                log_sink.write(log_event)
                log_count += 1

    # 종료 처리
    log_sink.close()
    db_client.close()

    # Queue에 로그 수 전달 (멀티프로세스 집계용)
    if log_count_queue is not None:
        log_count_queue.put(log_count)


def run_streaming_mode(
    config: dict,
    date_generator: 'LogDateGenerator',
    user_selector: 'UserSelector',
    user_event_controller: 'UserEventController',
    log_contents: 'LogContents',
    log_sink: 'LogSink'
):
    """
    Streaming 모드 실행

    실행 흐름:
    1. DateGenerator: 현재 시간 반환
    2. 각 루프마다:
       - UserSelector: 유저 선택 (신규/기존) + 현재 상태 확인
       - UserEventController: 상태 기반 다음 액션 결정 + 상태 전이
       - LogContents: 로그 내용 생성
       - LogSink: 로그 출력 (MPS 제어 포함)
    """
    print(f"\n🌊 Streaming 모드")
    print(f"⚠️  종료하려면 Ctrl+C를 누르세요\n")

    log_count = 0
    start_time = time.time()

    try:
        while True:
            # Stage 1: 현재 타임스탬프
            timestamp = date_generator.generate_now()

            # Stage 2: 유저 선택
            user, current_state = user_selector.select_user(timestamp)

            # Stage 3: 상태 기반 다음 액션 결정 + 상태 전이
            # (user_controller가 첫 로그인 시 access-in을 자동으로 반환)
            event_type, next_state, additional_data = user_event_controller.select_event(
                user=user,
                current_state=current_state,
                timestamp=timestamp
            )

            # Stage 4: 로그 내용 생성
            log_event = log_contents.generate(
                user=user,
                event_type=event_type,
                timestamp=timestamp,
                additional_data=additional_data
            )

            # 상태 업데이트
            user_selector.update_user_state(user, next_state)

            # Stage 5: 로그 출력
            if log_event:
                # log_event가 튜플인 경우 (contents-start 패턴: (로그 리스트, 패턴 종료 시간))
                if isinstance(log_event, tuple):
                    logs, pattern_end_time = log_event
                    # 유저를 패턴 종료 시간까지 차단
                    user.blocked_until = pattern_end_time
                    for single_log in logs:
                        log_sink.write(single_log)
                        log_count += 1
                # log_event가 리스트인 경우 (하위 호환성 유지)
                elif isinstance(log_event, list):
                    for log in log_event:
                        log_sink.write(log)
                        log_count += 1
                # 일반 로그
                else:
                    log_sink.write(log_event)
                    log_count += 1

            # 진행 상황 출력
            if log_count % 100 == 0:
                elapsed = time.time() - start_time
                current_mps = log_count / elapsed if elapsed > 0 else 0
                print(f"   총 로그: {log_count:,}개 | 현재 MPS: {current_mps:.1f}")

    except KeyboardInterrupt:
        print("\n⚠️  사용자에 의해 중단됨")
        total_elapsed = time.time() - start_time
        print(f"   총 로그: {log_count:,}개")
        print(f"   소요 시간: {total_elapsed:.1f}초")
        if total_elapsed > 0:
            print(f"   평균 MPS: {log_count / total_elapsed:.1f}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️ 사용자에 의해 중단됨")
    except Exception as e:
        print(f"\n\n❌ 오류 발생: {e}")
        import traceback
        traceback.print_exc()