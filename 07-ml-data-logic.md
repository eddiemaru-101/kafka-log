# 로그 이벤트 → Feature 매핑표

---

## 1. 접속 관련 Feature

| 도메인 | 로그 이벤트 (event_category / event_type) | 필요 정보 (detail) | Feature 명 | 한글명 | 이탈 신호 해석 |
|---|---|---|---|---|---|
| 접속 | access / in (1 / 1) | user_id, timestamp | login_frequency_30d | 최근 30일 로그인 횟수 | 로그인 횟수 감소 |
| 접속 | access / in (1 / 1) | user_id, timestamp | days_since_last_login | 마지막 로그인 이후 경과 일수 | 장기간 미접속 |

---

## 2. 콘텐츠 시청 관련 Feature

| 도메인 | 로그 이벤트 | 필요 정보 (detail) | Feature 명 | 한글명 | 이탈 신호 해석 |
|---|---|---|---|---|---|
| 시청 | contents / start, stop (2 / 4,5) | user_id, contents_id, timestamp | total_watch_hours_7d | 최근 7일 총 시청 시간 | 시청 시간 감소 |
| 시청 | contents / start (2 / 4) | user_id, timestamp | watch_frequency_30d | 최근 30일 시청 일수 | 시청 일수 감소 |
| 시청 | contents / start (2 / 4) | user_id, contents_id, timestamp | unique_contents_watched_30d | 최근 30일 시청 고유 콘텐츠 수 | 콘텐츠 다양성 감소 |
| 시청 | contents / pause, resume (2 / 6,7) | user_id, timestamp | pause_resume_ratio | 일시정지/재시작 비율 | 시청 완료율 하락 |
| 시청 | contents / start (2 / 4) | user_id, timestamp | days_since_last_watch | 마지막 시청 이후 경과 일수 | 장기간 미시청 |
| 시청 | contents / start (2 / 4) | user_id, contents_id, contents_type | movie_vs_tv_ratio | 영화/TV 시청 비율 | 시청 패턴 변화 |

---

## 3. 탐색 활동 관련 Feature

| 도메인 | 로그 이벤트 | 필요 정보 (detail) | Feature 명 | 한글명 | 이탈 신호 해석 |
|---|---|---|---|---|---|
| 탐색 | search / search (6 / 11) | user_id, term, timestamp | search_count_30d | 최근 30일 검색 횟수 | 검색 중단 |
| 탐색 | contents / start + TMDB 메타 | user_id, contents_id, genre_names | genre_diversity_score | 시청 장르 다양성 점수 | 장르 다양성 감소 |

---

## 4. 인게이지먼트 관련 Feature

| 도메인 | 로그 이벤트 | 필요 정보 (detail) | Feature 명 | 한글명 | 이탈 신호 해석 |
|---|---|---|---|---|---|
| 인게이지먼트 | contents / like_on (2 / 8) | user_id, contents_id, timestamp | like_count_30d | 최근 30일 좋아요 수 | 좋아요 감소 |
| 인게이지먼트 | review / review (3 / 10) | user_id, contents_id, rating, timestamp | review_count_total | 총 리뷰 작성 수 | 리뷰 작성 중단 |

---

## 5. 고객센터 관련 Feature

| 도메인 | 로그 이벤트 | 필요 정보 (detail) | Feature 명 | 한글명 | 이탈 신호 해석 |
|---|---|---|---|---|---|
| 고객센터 | support / inquiry (7 / 12) | user_id, inquiry_type, timestamp | cs_inquiry_count_30d | 최근 30일 고객센터 문의 수 | 불만/문의 급증 |

---

## 6. 구독 정보 기반 Feature (user_subscriptions 테이블)

| 데이터 소스 | 필요 컬럼 | Feature 명 | 한글명 | 이탈 신호 해석 |
|---|---|---|---|---|
| user_subscriptions | user_id, start_date, end_date | subscription_tenure_days | 현재 구독 유지 일수 | 짧은 구독 유지 기간 |
| user_subscriptions | user_id, subscription_id | subscription_type | 구독 유형 | 저가 플랜 사용 |
| user_subscriptions | user_id | subscription_change_count | 구독 변경 이력 횟수 | 잦은 구독 변경 |

---

## 7. 고객 속성 Feature (users 테이블)

| 데이터 소스 | 필요 컬럼 | Feature 명 | 한글명 | 이탈 신호 해석 |
|---|---|---|---|---|
| users | birth_date | age | 나이 | 특정 연령대 이탈 경향 |
| users | gender | gender | 성별 | 성별별 이탈 경향 |
| users | is_adult_verified | is_adult_verified | 성인 인증 여부 | 미인증 사용자 이탈 |
| users | push_opt_in | push_opt_in | 푸시 알림 수신 여부 | 푸시 수신 거부 |
| users | device_last_used | device_type_primary | 주 사용 디바이스 | 특정 디바이스 이탈 경향 |
