"""Decision 627 completion: per-day counters on the space's local day, notices in the space's timezone.

The 13 sites once pinned here (CENSUS-D04-3..15) were repaired at the cause. Platform-global OTP counters have no
owning space, so their UTC accounting day is reviewed and exempt.
"""
EXEMPTIONS = {
    'apps/makerspaces/limits_reservations.py::reserve_platform_otp_quota#date-extraction:1': ('a78e64eb28e08f4d5722a3515a55fe08ff015e06b845e8d2a821f0b002bd5050',
        'DailyOtpEmailCounter is a platform-global daily counter with no owning space; the UTC day is the platform accounting day.'),
    'apps/makerspaces/limits_reservations.py::reserve_platform_otp_sms_quota#date-extraction:1': ('a78e64eb28e08f4d5722a3515a55fe08ff015e06b845e8d2a821f0b002bd5050',
        'The platform OTP SMS counter is global and has no owning space; the UTC day is the platform accounting day.'),
}
GAPS = {}
DEFECTS = {}  # decision 627 sites fixed in product wave L (DEFECTS-L.md): 13 pins removed.
