import random
from typing import Tuple, Optional
from datetime import date, datetime
from dateutil.relativedelta import relativedelta

# schemas에서 Enum 가져오기
from schemas.enum import (
    UserState,
    ActivityLevel,
    EventCategory,
    EventType
)


class UserEventController:
    """
    유저 상태 기반 이벤트 결정 컨트롤러

    책임:
    - 유저의 현재 상태를 기반으로 발생 가능한 로그 타입 결정
    - 선택된 로그 타입에 따른 다음 상태 결정
    - 상태 전이 확률 관리
    
    주의:
    - User 객체는 UserSelector가 관리
    - 이 클래스는 User 인스턴스를 받아서 어떤 로그를 발생시킬지만 결정
    """

    def __init__(self, config: dict):
        """
        Args:
            config: config.toml의 전체 설정
        """
        self.config = config
        
        # 상태별 전이 확률 (config에서 읽거나 기본값 사용)
        self.state_transitions = self._load_state_transitions()

        # 구독 경과 기간별 행동 패턴 설정
        self.subscription_behavior = self.config.get("subscription_behavior", {})

        print(f"✅ UserEventController 초기화 완료")

    def _get_subscription_months(self, subscription_start_date: Optional[date], current_date: date) -> int:
        """
        구독 경과 개월 수 계산

        Args:
            subscription_start_date: 구독 시작일
            current_date: 현재 날짜 (로그 타임스탬프의 date)

        Returns:
            경과 개월 수 (0, 1, 2, ...)
        """
        if subscription_start_date is None:
            return 0

        # relativedelta를 사용하여 정확한 개월 수 계산
        delta = relativedelta(current_date, subscription_start_date)
        months = delta.years * 12 + delta.months

        return months

    def _get_click_multiplier(self, subscription_months: int) -> float:
        """
        구독 경과 개월에 따른 contents-click multiplier 반환

        Args:
            subscription_months: 구독 경과 개월 수

        Returns:
            multiplier 값 (0.7 ~ 1.3)
        """
        if not self.subscription_behavior:
            return 1.0  # 설정 없으면 기본값

        # 신규 구독자 (0-2개월)
        new_months = self.subscription_behavior.get("new_subscriber_months", [0, 2])
        if new_months[0] <= subscription_months <= new_months[1]:
            return self.subscription_behavior.get("new_subscriber_click_multiplier", 1.3)

        # 활성 구독자 (3-5개월)
        active_months = self.subscription_behavior.get("active_subscriber_months", [3, 5])
        if active_months[0] <= subscription_months <= active_months[1]:
            return self.subscription_behavior.get("active_subscriber_click_multiplier", 1.0)

        # 장기 구독자 (6개월+)
        long_months = self.subscription_behavior.get("long_subscriber_months", [6, 999])
        if subscription_months >= long_months[0]:
            return self.subscription_behavior.get("long_subscriber_click_multiplier", 0.7)

        return 1.0  # 기본값

    def _load_state_transitions(self) -> dict:
        """
        상태별 이벤트 발생 확률 로드

        Returns:
            상태별 전이 확률 딕셔너리
        """
        # config에서 읽어오거나 기본값 사용
        return self.config.get("user_event_transitions", {
            "MAIN_PAGE": {
                "subscribed": {
                    "access-out": 0.10,
                    "contents-click": 0.50,
                    "subscription-stop": 0.05,
                    "register-out": 0.02,
                    "search-search": 0.25,
                    "support-inquiry": 0.08,
                },
                "not_subscribed": {
                    "subscription-start": 0.30,
                    "contents-click": 0.40,
                    "search-search": 0.20,
                    "register-out": 0.02,
                    "support-inquiry": 0.08,
                }
            },
            "CONTENT_PAGE": {
                "subscribed": {
                    "contents-start": 0.67,
                    "contents-like_on": 0.16,
                    "contents-like_off": 0.06,
                    "review-review": 0.11,
                },
                "not_subscribed": {
                    "contents-like_on": 0.75,
                    "contents-like_off": 0.25,
                }
            }
        })

    def select_event(
        self,
        user,
        current_state: UserState,
        timestamp: datetime = None
    ) -> Tuple[Optional[str], UserState, Optional[dict]]:
        """
        유저 상태 기반 다음 이벤트 선택

        Args:
            user: User 객체
            current_state: 현재 유저 상태
            timestamp: 현재 타임스탬프 (구독 경과 기간 계산용)

        Returns:
            (event_type, next_state, additional_data)
        """
        # NOT_LOGGED_IN 상태: 무조건 access-in 발생 후 MAIN_PAGE로 전이
        if current_state == UserState.NOT_LOGGED_IN:
            user.has_logged_in_today = True
            return "access-in", UserState.MAIN_PAGE, None

        if current_state == UserState.MAIN_PAGE:
            return self._handle_main_page(user, timestamp)

        elif current_state == UserState.CONTENT_PAGE:
            return self._handle_content_page(user.is_subscribed, user.activity_level)

        elif current_state == UserState.USER_OUT:
            return None, UserState.USER_OUT, None

        else:
            return None, UserState.USER_OUT, None
        
        

    def _handle_main_page(self, user, timestamp: Optional[datetime] = None) -> Tuple[str, UserState, Optional[dict]]:
        """
        MAIN_PAGE 상태 처리 (구독 경과 기간에 따라 contents-click 확률 동적 조정)

        Args:
            user: User 객체
            timestamp: 현재 타임스탬프
        """

        if user.is_subscribed:
            probs = dict(self.state_transitions["MAIN_PAGE"]["subscribed"])  # 복사본 생성

            # 구독자인 경우 경과 기간에 따라 contents-click 확률 조정
            if timestamp and user.subscription_start_date:
                current_date = timestamp.date() if isinstance(timestamp, datetime) else timestamp
                subscription_months = self._get_subscription_months(user.subscription_start_date, current_date)
                click_multiplier = self._get_click_multiplier(subscription_months)

                # contents-click 확률 조정
                original_click = probs.get("contents-click", 0.53)
                adjusted_click = original_click * click_multiplier

                # 다른 확률들을 정규화하여 합계를 1.0으로 유지
                other_events = {k: v for k, v in probs.items() if k != "contents-click"}
                other_sum = sum(other_events.values())
                remaining_prob = 1.0 - adjusted_click

                # 정규화
                if other_sum > 0:
                    normalize_factor = remaining_prob / other_sum
                    for key in other_events:
                        probs[key] = other_events[key] * normalize_factor

                probs["contents-click"] = adjusted_click
        else:
            probs = self.state_transitions["MAIN_PAGE"]["not_subscribed"]

        # 가중치 기반 랜덤 선택
        event = random.choices(
            list(probs.keys()),
            weights=list(probs.values())
        )[0]
        
        # 이벤트별 다음 상태 결정
        if event == "access-out":
            return "access-out", UserState.USER_OUT, None
        
        elif event == "contents-click":
            return "contents-click", UserState.CONTENT_PAGE, {"need_content": True}
        
        elif event == "subscription-stop":
            return "subscription-stop", UserState.MAIN_PAGE, {"update_subscription": False}
        
        elif event == "register-out":
            return "register-out", UserState.USER_OUT, {"delete_user": True}
        
        elif event == "search-search":
            return "search-search", UserState.MAIN_PAGE, None
        
        elif event == "support-inquiry":
            return "support-inquiry", UserState.MAIN_PAGE, None
        
        elif event == "subscription-start":
            return "subscription-start", UserState.MAIN_PAGE, {"update_subscription": True}
        
        else:
            # 기본값
            return "access-out", UserState.USER_OUT, None

    def _handle_content_page(
        self,
        is_subscribed: bool,
        activity_level: Optional[ActivityLevel] = None
    ) -> Tuple[Optional[str], UserState, Optional[dict]]:
        """
        CONTENT_PAGE 상태 처리

        contents-start 이벤트는 패턴에 따라 모든 로그를 한번에 생성하고
        바로 MAIN_PAGE로 전이

        모든 이벤트 후 CONTENT_PAGE → MAIN_PAGE로 전이
        (콘텐츠 상세 페이지에서 행동 후 메인으로 돌아가는 흐름)
        """
        if is_subscribed:
            probs = self.state_transitions["CONTENT_PAGE"]["subscribed"]
        else:
            probs = self.state_transitions["CONTENT_PAGE"]["not_subscribed"]

        event = random.choices(
            list(probs.keys()),
            weights=list(probs.values())
        )[0]

        if event == "contents-start":
            # activity_level을 additional_data에 포함 (로그 생성 시 시청시간 계산용)
            # 패턴에 따라 모든 재생 로그 생성 후 MAIN_PAGE로 전이
            return "contents-start", UserState.MAIN_PAGE, {
                "need_episode": True,
                "activity_level": activity_level
            }

        elif event == "contents-like_on":
            return "contents-like_on", UserState.MAIN_PAGE, None

        elif event == "contents-like_off":
            return "contents-like_off", UserState.MAIN_PAGE, None

        elif event == "review-review":
            return "review-review", UserState.MAIN_PAGE, None

        elif event == "subscription-start":
            return "subscription-start", UserState.MAIN_PAGE, {"update_subscription": True}

        elif event == "subscription-stop":
            return "subscription-stop", UserState.MAIN_PAGE, {"update_subscription": False}

        elif event == "access-out":
            return "access-out", UserState.USER_OUT, None

        else:
            # 알 수 없는 이벤트는 MAIN_PAGE로
            return None, UserState.MAIN_PAGE, None

    def get_event_category_code(self, event_type: str) -> int:
        """
        event_type에서 카테고리 코드 추출
        
        Args:
            event_type: "category-type" 형식 (예: "access-in")
            
        Returns:
            카테고리 코드 (1~7)
        """
        category = event_type.split("-")[0]
        
        mapping = {
            "access": EventCategory.ACCESS.value,
            "contents": EventCategory.CONTENTS.value,
            "review": EventCategory.REVIEW.value,
            "subscription": EventCategory.SUBSCRIPTION.value,
            "register": EventCategory.REGISTER.value,
            "search": EventCategory.SEARCH.value,
            "support": EventCategory.SUPPORT.value,
        }
        
        return mapping.get(category, 1)

    def get_event_type_code(self, event_type: str) -> int:
        """
        event_type에서 타입 코드 추출
        
        Args:
            event_type: "category-type" 형식 (예: "access-in")
            
        Returns:
            타입 코드 (1~12)
        """
        type_name = event_type.split("-")[1]
        
        mapping = {
            "in": EventType.IN.value,
            "out": EventType.OUT.value,
            "click": EventType.CLICK.value,
            "start": EventType.START.value,
            "stop": EventType.STOP.value,
            "pause": EventType.PAUSE.value,
            "resume": EventType.RESUME.value,
            "like_on": EventType.LIKE_ON.value,
            "like_off": EventType.LIKE_OFF.value,
            "review": EventType.REVIEW.value,
            "search": EventType.SEARCH.value,
            "inquiry": EventType.INQUIRY.value,
        }
        
        return mapping.get(type_name, 1)