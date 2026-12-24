from rest_framework.throttling import AnonRateThrottle, UserRateThrottle


class AuthRateThrottle(AnonRateThrottle):
    """Rate limits Telegram authentication requests to prevent replay and brute-force attempts."""

    scope = "auth"
    rate = "10/minute"


class InviteShareThrottle(UserRateThrottle):
    """Rate limits invitations, each of which is a request to Telegram."""

    scope = "invite_share"
    rate = "20/minute"


class ReminderThrottle(UserRateThrottle):
    """Rate limits manual reminders, each of which is a message to a renter."""

    scope = "reminder"
    rate = "20/minute"


class SensitiveActionThrottle(UserRateThrottle):
    """Rate limits sensitive mutating actions such as manual payment recording."""

    scope = "sensitive"
    rate = "5/minute"
