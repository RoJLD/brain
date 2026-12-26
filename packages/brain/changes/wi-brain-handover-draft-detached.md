section: Fixes

- The hand-over note finds its chain and tells the children's true state (`wi-brain-handover-draft-detached`,
  `wi-brain-handover-chain-log-overwrite`, `wi-brain-handover-draft-children`):
  - `brain handover draft` of a coordinator the app detached names its predecessor, the chain log and its last lines;
  - a note written the same day no longer replaces the chain log: it goes beside it (`<name>-2.md`), and the UPDATE lines
    a draft copies are quoted, so that the draft never passes for the log;
  - a question answered since a child's last report is no longer said to wait; where the app runs on another machine, a
    child that ended is listed with its pull request and its question, and one started since the last `brain usage` is
    there.
- The master's watch counts an ended child as open where the app runs on another machine, since the app may resume it
  (`wi-brain-remote-ended-children-readers`), and a lot that started one session is no longer told to hand over at the
  coordinators' threshold (`wi-brain-handover-notice-any-lot`).
- `brain resume` of a coordinator names the stalled children its archived predecessors left it
  (`wi-brain-child-stalled-succession`).
