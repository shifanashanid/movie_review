from rest_framework.throttling import UserRateThrottle


class ReviewThrottle(UserRateThrottle):
    throttle_scope = "review"

    def allow_request(self, request, view):
        print("🔥 REVIEW THROTTLE RUNNING")
        return super().allow_request(request, view)


