"""Machine availability and service workflow values."""

# Staff input and workflow validation accept the same recorded reasons.
MACHINE_JOB_FAILURE_CODES = ('adhesion', 'nozzle_jam', 'material_ran_out', 'machine_fault', 'power_cut', 'operator_error', 'file_problem', 'material_defect', 'other')
MACHINE_DOWNTIME_STATES = ("maintenance", "offline")
