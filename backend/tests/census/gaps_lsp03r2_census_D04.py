"""D04 rows for operations added by line-spaces-03-r2 (O2 receipt back-off, O5 announcement claims)."""

GAPS = {
    'apps/makerspaces/storage_reservation_cleanup.py::_back_off': ('367978504c5332f9efcd4cab25798bf43fdb2ac1c8412c03a3f26c0560b2ffa2', 'CENSUS-D04-PROOF-176315', 'No executable DST/month/year boundary adapter; signals: call:timedelta.'),
    'apps/space_controls/announcement_claims.py::stuck': ('253463ac76804d88a3e602608f1b7469d9a38badabb0cf144704afcbd824c936', 'CENSUS-D04-PROOF-176316', 'No executable DST/month/year boundary adapter; signals: temporal-comparison.'),
    'apps/space_controls/announcements.py::_claim_sends': ('a79d368412712e5723103e7122df66bc3933bd5ca53cf92048ccdcd6938b4652', 'CENSUS-D04-PROOF-176317', "No executable DST/month/year boundary adapter; signals: temporal-comparison. Current boundary expressions: status(row, now) != 'live'"),
}
