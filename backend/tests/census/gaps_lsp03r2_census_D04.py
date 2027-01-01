"""D04 rows for operations added by line-spaces-03-r2 (O2 receipt back-off, O5 announcement claims)."""

GAPS = {
    'apps/makerspaces/storage_reservation_cleanup.py::_back_off': ('c5a3d9c1130dc9972b2b5291847c0c4bc0becfa6b1dcf1529efd2c16d936455b', 'CENSUS-D04-PROOF-176315', 'No executable DST/month/year boundary adapter; signals: call:timedelta.'),
    'apps/space_controls/announcement_claims.py::stuck': ('253463ac76804d88a3e602608f1b7469d9a38badabb0cf144704afcbd824c936', 'CENSUS-D04-PROOF-176316', 'No executable DST/month/year boundary adapter; signals: temporal-comparison.'),
    'apps/space_controls/announcements.py::_claim_sends': ('e08e28629ce3fbae45f2fc0b3b39995a17af577ae2a76e062737d2a6ab3e4511', 'CENSUS-D04-PROOF-176317', "No executable DST/month/year boundary adapter; signals: temporal-comparison. Current boundary expressions: status(row, now) != 'live'"),
}
