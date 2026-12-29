section: Fixes

- A scheduled `brain night run --apply` starts at its times alone: the task that `brain schedule install` writes tells the
  Task Scheduler and systemd to refuse a start on demand (`Start-ScheduledTask`, `schtasks /run`, `systemctl start`). One
  installed before is updated by the next `--apply`; the other schedules do not change (`wi-brain-night-start-guard`).
