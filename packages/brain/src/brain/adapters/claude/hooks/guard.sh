#!/usr/bin/env bash
# Run the PreToolUse guards (hooks/guard.py, brain/guards.py) on the hook's JSON on stdin; $1 is shell (Bash,
# PowerShell, Monitor) or edit (Edit, Write, MultiEdit, NotebookEdit). A refusal is one JSON line on stdout; nothing else is
# printed. Uses $BRAIN_PYTHON, else the brain command's venv (<BRAIN_HOME>/venv: the installed engine), else python3,
# else python, skipping the Windows Store stubs. It always exits 0, so a guard never breaks a session: on an error the
# call goes through, except where a leak is possible (COMPAT-4; T29: a guard's
# error fails closed): when no Python is found, or the one found cannot run guard.py (it cannot import
# brain: a broken or missing venv), a shell command that names git and commit or push (commits_or_pushes) or a gesture
# of the owner-only registry (owner_gesture), and the desktop app's scheduled-tasks tool, are refused, the reason
# naming the fix (brain update, the installer).
# The Python judges within a soft deadline per category (brain/guards.py); this script
# stops it at BRAIN_GUARD_KILL_S (28 s), before hooks.json's 30 s kill lets the call through, and decides by the same
# fail modes (run_guard, out_of_time).

# needs_python KIND JSON: whether the guards have anything to read. A shell command that names neither gh, nor git
# but to read (git [-C DIR | --no-pager | -P] SUB, SUB in brain/guards.py's GIT_READS, without --output or a pager
# option: tests/test_guards.py checks the list against the guards' tables), nor anything that writes a file, nor a
# program of the owner and power guards, nor a search program with a root of the machine or of a drive in sight (the
# search guard), has not: no Python started. Writing is a >
# that is not a descriptor copy (2>&1, >&2) or a discard (>/dev/null, PowerShell's >$null: drop_discards), sed with -i or --in-place, or a name of
# brain/guards.py's tables (programs and cmdlets that write, interpreters, shells), looked for in the command only (its
# JSON string, escapes and all), not in the tool name or the description. tests/test_guards.py sources this file to
# check it against the tables, and against the programs of permissions.yaml's deny rules; the node lifecycle CLIs of
# config.json's power.node_clis come from <BRAIN_HOME>/cache/node-clis.txt, which brain/guards.py (node_tools) keeps
# as an alternation, since this hook cannot find config.json (the plugin runs from a cached copy): none until the
# first Python run writes it.
{ . "${BASH_SOURCE[0]%[!A-Za-z0-9._-]*}/common.sh" || { selftime_bash() { :; }; brain_python() { return 1; }; brain_config() { :; }; floor_setting() { :; }; }; } 2>/dev/null  # brain_t0, selftime_bash, brain_python, brain_config, floor_setting

# The proofs of the brain's home (brain/stampguard.py's FOLDERS and CACHE; tests/test_stampguard.py checks the two against
# each other) as a path or a string names them, in the hook's JSON (a backslash is doubled): a call that names one starts
# Python whatever its program is, and proof_write reads them when no Python can.
proof_names='[\\/"'"'"'](public-check|merge-ready)([^A-Za-z0-9_.-]|$)|(^|[^A-Za-z0-9_.-])(public-check|merge-ready)[\\/"'"'"']|reviews[\\/]+stamps([^A-Za-z0-9_-]|$)|cache[\\/]+(never\.json|node-clis\.txt|private-(text|ids)\.json|governor(-app)?\.json|sessions-app\.json)|\.brain[\\/]+cache[\\/]+(yaml|index)([^A-Za-z0-9_-]|$)'

proof_after='([^a-z0-9_.\\/-]|\\[nrt"]|$|[\\/]+([^a-z0-9_.\\/-]|$|(cache|reviews)([^a-z0-9_.-]|$)))'
proof_home='(\.brain|brain_home[}"'"'"']*)'"$proof_after"

# proof_near TEXT: whether a text names a proof, in any case (nocasematch: the bash 3.2 of macOS cannot lower one), or a folder that holds one: the home itself, its cache/ or its
# reviews/, by « .brain », BRAIN_HOME or the folder's own name (what the call then writes by a relative name lands there).
proof_near() {
  local own=${BRAIN_HOME:-} found=1
  own=${own%[\\/]}; own=${own##*[\\/]}
  shopt -s nocasematch
  if [[ $1 =~ $proof_names || $1 =~ $proof_home ]] || [[ -n $own && $1 =~ [\\/]"$own"$proof_after ]]; then found=0; fi
  shopt -u nocasematch
  return $found
}

# drop_discards TEXT JSON: TEXT, in $kept, without the redirections that write no file: a descriptor's copy (2>&1), a >
# to /dev/null, and to $null in PowerShell alone (elsewhere it is a variable like another). Each is a whole word: with
# anything stuck to it, it names a file. The text gets a space at its end, so that a match always holds the character
# that ends its word: the replacement, by its text, then never falls on a longer name. At most 64 (each reads the whole
# text again); the next one stays, and the guards judge the call.
drop_discards() {
  local null='' powershell='"tool_name"[[:space:]]*:[[:space:]]*"PowerShell"' left=64
  [[ $2 =~ $powershell ]] && null='| ?\$null'
  local discard='>(&[0-9]| ?/dev/null'"$null"')([[:space:];|&)]|\\[nrt])'
  kept="$1 "
  while ((left-- > 0)) && [[ $kept =~ $discard ]]; do kept=${kept/"${BASH_REMATCH[0]}"/"${BASH_REMATCH[2]}"}; done
}

# home_near TEXT READS JSON HOME KEYS: whether a call reaches the brain's home by what its words alone do not spell: the
# text with its variables (PowerShell's env: form too) replaced by the hook's own environment, the git commands
# needs_python takes out of it (READS, each whole) and the call's working folder, where one names .brain, HOME
# (BRAIN_HOME's own name), BRAIN_HOME, ipc or KEYS (the name of the folder of the file BRAIN_IPC_TOKEN_FILE names).
# At most 64 variables: past that, the guards read the call. In any case: the caller sets nocasematch.
home_near() {
  local all=$1 left=64 value cwd='"cwd"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)"'
  local variable='\$\{?(env:)?([A-Za-z_][A-Za-z0-9_]*)\}?' edge='(^|[^A-Za-z0-9_.-]|\\[nrt])' end='([^A-Za-z0-9_-]|$)'
  while [[ $all =~ $variable ]]; do
    ((left-- > 0)) || return 0
    value=${BASH_REMATCH[2]}
    case "$value" in all|text|rest|reads|kept) value= ;; *) value=${!value:-} ;; esac   # this script's own, not the environment's
    all=${all/"${BASH_REMATCH[0]}"/"$value"}
  done
  [[ $all == "$1" ]] && all=
  all+=" $2"
  [[ $3 =~ $cwd ]] && all+=" ${BASH_REMATCH[1]}"
  [[ $all == *brain_home* || $all =~ $edge(\.brain|ipc)$end ]] || [[ -n $4 && $all =~ $edge"$4"$end ]] ||
    [[ -n $5 && $all =~ $edge"$5"$end ]]
}

needs_python() {
  [ "$1" = "shell" ] || return 0
  local ws='"tool_name"[[:space:]]*:[[:space:]]*"Monitor".*"ws"[[:space:]]*:|"ws"[[:space:]]*:.*"tool_name"[[:space:]]*:[[:space:]]*"Monitor"'
  [[ $2 =~ $ws ]] && return 0   # a Monitor that opens an address, whatever else it says: the egress guard reads it
  case "$2" in *'gh '*) return 0 ;; esac
  local command='"command"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)"' text=$2 kept found
  [[ $2 =~ $command ]] && text=${BASH_REMATCH[1]}
  # git that only reads is taken out of the text; any other git (another subcommand, -c, --git-dir, an alias) stays,
  # and so does one whose -C folder is not a plain word: letters, digits, a path's signs, a doubled backslash (JSON's
  # one) before a name, a variable's name; no quote, nothing a shell runs or cuts. The space at the end and the 64: as
  # in drop_discards
  local gitread='(^|[^A-Za-z0-9_.-]|\\[nrt])git(\.exe)?[[:space:]]+((-C[[:space:]]+([A-Za-z0-9_./:~+=-]|\\\\[A-Za-z0-9_.-]|\$[A-Za-z_][A-Za-z0-9_]*|\$\{[A-Za-z_][A-Za-z0-9_]*\})+|--no-pager|-P)[[:space:]]+)*(status|log|diff|show|rev-parse|ls-files|ls-tree|blame|describe|shortlog|rev-list|merge-base|cat-file|name-rev|grep|check-ignore|count-objects|var|version|whatchanged|show-ref|for-each-ref)([^A-Za-z0-9_-])'
  local rest="$text " reads='' left=64
  while ((left-- > 0)) && [[ $rest =~ $gitread ]]; do
    reads+="${BASH_REMATCH[0]} "
    rest=${rest/"${BASH_REMATCH[0]}"/"${BASH_REMATCH[1]} ${BASH_REMATCH[7]}"}
  done
  rest=${rest% }   # the added space, taken back: the checks below read the end of the text
  case "$rest" in *git*) return 0 ;; esac
  [[ -n $reads && $rest =~ --output|--open-files-in-pager|[[:space:]]-O ]] && return 0
  proof_near "$2" && return 0   # its folder (cwd) is read too: Python, whatever its program is
  drop_discards "$text" "$2"
  case "$kept" in *'>'*) return 0 ;; esac
  local before='(^|[^A-Za-z0-9_.-]|\\[nrt])'
  local writers="$before"'(rm|rmdir|unlink|shred|tee|touch|mkdir|truncate|mv|cp|ln|install|rsync|scp|chmod|chown|chgrp|sort|'
  writers+='curl|perl|ruby|awk|gawk|dd|'
  writers+='tar|bsdtar|unzip|patch|wget|'
  writers+='find|xargs|py|node|bash|sh|zsh|dash|ksh|'
  writers+='pwsh|powershell|cmd|iex|invoke-expression|'
  writers+='set-content|add-content|clear-content|out-file|tee-object|export-csv|export-clixml|'
  writers+='new-item|remove-item|rename-item|copy-item|move-item|'
  writers+='start-transcript|expand-archive|compress-archive|'
  writers+='invoke-webrequest|invoke-restmethod|'
  writers+='sc|ac|clc|epcsv|ni|md|ri|rd|del|erase|rni|ren|cpi|copy|mi|move|iwr|irm|'
  writers+='rename|mklink|xcopy|robocopy|new-psdrive|subst|mount|bindfs|7za?|cpio|pax|'
  writers+='setenvironmentvariable)([^A-Za-z0-9_-]|$)|'
  writers+='python|'
  writers+='\[(system\.)?io\.|'
  writers+='\.(moveto|copyto|replace|delete|setaccesscontrol|setvalue|createsubkey|opensubkey|environment)[[:space:]]*\(|'
  writers+='wscript\.shell|'
  writers+="$before"'sed[^|;&]*[[:space:]]-(-in-place|[A-Za-z]*i)'
  # (.NET's [Environment]::SetEnvironmentVariable is a writer: it may set a variable the floor reads, FLOOR_ENV.)
  # The owner and power guards' programs (brain/guards.py: _owner_command, _power_command and their tables), the
  # --arm flag, the programs that decrypt (age, rage, gpg, sops, secret-tool, systemd-creds, security, Get-Secret,
  # Get-StoredCredential: brain/gestures.py, T05), the owner's gestures (brain/gestures.py, a line below for each;
  # tests/test_gestures.py checks each;
  # a brain command of theirs with a word the guard may not resolve, for guards.gestures_wide: brain schedule $x --apply), brain
  # handover and the chain root
  # hook (midsession, auto_root: _root_override), the words ipc, token (the machine's token file, brain/tokenguard.py)
  # and otel-headers
  # (brain ipc otel-headers, whatever runs it, quoted or not), the override's name, a magic packet's 0xFF, and the
  # third-party guard's claude plugin and skills add (_kit_command; its downloaders and shells are in the lists
  # already): claude or skills, then plugin or add as a later word, whatever comes between (a quote after a quoted claude.exe, global
  # options such as --model opus, a line continuation), and a claude command with an option, or a variable beside it,
  # that starts a session with fewer guards (brain/sessionflags.py), whatever text comes between, the option before it
  # or after: a prompt may hold a separator, and a variable the option.
  # One subject per line, each ending in its |, here and in the lists like it: a new word or gesture is a line of its
  # own, so that two pull requests that add one seldom write the same line.
  local owner_power="$before"'(schtasks|register-scheduledtask|set-scheduledtask|unregister-scheduledtask|enable-scheduledtask|disable-scheduledtask|register-scheduledjob|set-scheduledjob|unregister-scheduledjob|'
  owner_power+='new-service|set-service|remove-service|'
  owner_power+='nssm|crontab|at|batch|atrm|systemctl|systemd-run|systemd-creds|launchctl|'
  owner_power+='reg|new-itemproperty|set-itemproperty|sp|'
  owner_power+='install\.ps1|'
  owner_power+='ssh-keygen|age-keygen|r?age|sops|get-secret|get-storedcredential|gpg2?|'
  owner_power+='cmdkey|set-secret|remove-secret|register-secretvault|unregister-secretvault|set-secretstorepassword|reset-secretstore|new-storedcredential|remove-storedcredential|'
  owner_power+='security|secret-tool|'
  owner_power+='docker|npm|pnpm|yarn|az|gcloud|aws|argocd|'
  owner_power+='net|new-localuser|set-localuser|remove-localuser|rename-localuser|enable-localuser|disable-localuser|add-localgroupmember|remove-localgroupmember|useradd|usermod|userdel|passwd|chpasswd|chage|groupadd|groupmod|groupdel|gpasswd|'
  owner_power+='setx|'
  owner_power+='k3s|microk8s|kubectl|kubecolor|oc|helm|'
  owner_power+='https?|xh|'
  owner_power+='shutdown|poweroff|reboot|halt|psshutdown|rtcwake|logoff|pm-suspend|pm-hibernate|pm-suspend-hybrid|'
  owner_power+='stop-computer|restart-computer|init|telinit|loginctl|pmset|'
  owner_power+='osascript|dbus-send|busctl|gdbus|rundll32|nircmd|'
  owner_power+='wmic|invoke-cimmethod|invoke-wmimethod|'
  owner_power+='bcdedit|efibootmgr|ipmitool|racadm|'
  owner_power+='k3s-killall\.sh|k3s-uninstall\.sh|k3s-agent-uninstall\.sh|'
  owner_power+='wakeonlan|wol|etherwake|ether-wake|wakemeonlan|mc-wol|wolcmd|send-wol|invoke-wakeonlan|send-wakeonlan|'
  owner_power+='sigma_node_power|forge_boot|pxe_router|'
  owner_power+='telegram-send|tg|telegram|'
  owner_power+='power|'
  owner_power+='ssh|plink|'
  owner_power+='start-process|saps|start|'
  owner_power+='brain_guard_allow|ipc|token|otel-headers|0xff|gh|git|255)([^A-Za-z0-9_-]|$)|'
  owner_power+='--arm([^A-Za-z0-9_-]|$)|'
  owner_power+='usage[^|;&]*allow([^A-Za-z0-9_-]|$)|'
  owner_power+='handover([^A-Za-z0-9_-]|$)|'
  owner_power+='midsession|'
  owner_power+='auto_root|'
  owner_power+='schedule[^|;&]*install([^A-Za-z0-9_-]|$)|'
  owner_power+='night[^|;&]*run([^A-Za-z0-9_-]|$)|'
  owner_power+='vault[^|;&]*(open|drill|device|reseal)([^A-Za-z0-9_-]|$)|'
  owner_power+='blob[^|;&]*get([^A-Za-z0-9_-]|$)|'
  owner_power+='secrets[^|;&]*(env|import|reseal)([^A-Za-z0-9_-]|$)|'
  owner_power+='queue[^|;&]*apply([^A-Za-z0-9_-]|$)|'
  owner_power+='release[^|;&]*(tag|apply)([^A-Za-z0-9_-]|$)|'
  owner_power+='task[^|;&]*(add|done|defer)([^A-Za-z0-9_-]|$)|'
  owner_power+='owner[^|;&]*(set|pushback)([^A-Za-z0-9_-]|$)|'
  owner_power+='(^|[^A-Za-z0-9_.-]|-[A-Za-z]*m)brain(\.(exe|cmd|bat|ps1))?[^|;&]*[^A-Za-z0-9_-](update|uninstall)([^A-Za-z0-9_-]|$)|'
  owner_power+='brain[^|;&]*[^A-Za-z0-9_-]launch([^A-Za-z0-9_-][^|;&]*)?--a|'
  owner_power+='(^|[^A-Za-z0-9_.-]|-[A-Za-z]*m)brain(\.(exe|cmd|bat|ps1))?([[:space:]]|\\[nrt])[^|;&]*[$`%@]|'
  owner_power+='[$][A-Za-z_{(][^|;&[:space:]]*[[:space:]]+[^|;&]*(usage|schedule|night|vault|blob|secrets|queue|handover|update|uninstall|launch|ipc|release|task|owner)([^A-Za-z0-9_-]|$)|'
  owner_power+='claude.*--(allow-)?(dangerously|permission-mode|setting|safe-mode|bare|restricted)|'
  owner_power+='--(allow-)?(dangerously|permission-mode|setting|safe-mode|bare|restricted).*claude|'
  owner_power+="$before"'claude(-code(@[^[:space:]"\\]*)?)?(\.(exe|cmd|ps1))?(\\"|'"'"')?([[:space:]]|\\[nrt])(.*[^\\])?[$`%@]|'
  owner_power+='claude_code_(simple|safe_mode|restricted)|'
  owner_power+='dangerously_skip_permissions|'
  owner_power+='claude_config_dir|'
  owner_power+='claudecode|'
  owner_power+='claude_code_entrypoint|'
  owner_power+='brain_agent_session|'
  owner_power+='win32shutdown|'
  owner_power+='setsuspendstate|'
  owner_power+='exitwindowsex|'
  owner_power+='initiatesystemshutdown|'
  owner_power+='win32_operatingsystem|'
  owner_power+="$before"'(claude(\.exe)?|skills(@[^[:space:]]*)?)(([^A-Za-z0-9_-]|\\[nrt]).*)?([[:space:]]|\\[nrt])(plugins?|add)([^A-Za-z0-9_-]|$)'
  # node-clis.txt: line 1 the alternation, line 2 its format (brain.guards.NODE_CLI_FORMAT; none before 0.3.2): with
  # another format the pre-filter cannot read the CLIs, so the guards read the command
  local clis='' form='' cache="${BRAIN_HOME:-${USERPROFILE:-$HOME}/.brain}/cache/node-clis.txt"
  [ -f "$cache" ] && { IFS= read -r clis; IFS= read -r form; } < "$cache"
  [[ -n $form && $form != '#brain.node-clis/v1' ]] && return 0
  local node_clis="$before($clis)([^A-Za-z0-9_-]|$)"
  # the machine's token (brain/tokenguard.py), only under config.json guards.refuse_token_read (read by awk, no
  # Python): the brain's home named (.brain, BRAIN_HOME's folder, $BRAIN_HOME), the token file's name or
  # $BRAIN_IPC_TOKEN_FILE, any case; the words ipc and token are in owner_power
  local tokfile=${BRAIN_IPC_TOKEN_FILE:-} homename=${BRAIN_HOME:-} edge='(^|[^A-Za-z0-9_.-]|\\[nrt])' keys='' named=
  local token_home="$edge"'\.brain([\\/"]|$)'
  [[ $tokfile == *[\\/]* ]] && { keys=${tokfile%[\\/]*}; keys=${keys%[\\/]}; keys=${keys##*[\\/]}; }
  tokfile=${tokfile%[\\/]}; tokfile=${tokfile##*[\\/]}; homename=${homename%[\\/]}; homename=${homename##*[\\/]}
  shopt -s nocasematch
  [[ $rest =~ $token_home || $rest == *brain_home* || $rest == *brain_ipc_token_file* ]] && named=1
  [[ -n $tokfile && $rest == *"$tokfile"* ]] && named=1
  [[ -n $homename && $rest =~ $edge"$homename"([\\/\"]|$) ]] && named=1
  [[ -n $keys && $rest =~ $edge"$keys"([^A-Za-z0-9_-]|$) ]] && named=1
  [ -n "$named" ] || { home_near "$text" "$reads" "$2" "$homename" "$keys" && named=1; }
  shopt -u nocasematch
  [ -n "$named" ] && [ -n "$(floor_setting "$(brain_config "${root:-}")" refuse_token_read guards)" ] && return 0
  # plain: the text with its quotes (JSON's \" too), escaping backslashes and PowerShell backticks dropped (b\rain,
  # ins''tall, "us"age, us`age: a shell reads brain usage), made only when the text holds one
  local plain=
  if [[ $rest == *\\* || $rest == *"'"* || $rest == *'`'* ]]; then
    plain=${rest//'\\\n'/}   # a word cut by a line continuation (JSON's \\ then \n)
    plain=${plain//'\"'/}; plain=${plain//\\\\/}; plain=${plain//"'"/}; plain=${plain//'`'/}
  fi
  # envset: what may set a variable the floor watches (brain/floor.py's watched, env_assign and ENV_DYNAMIC, any
  # case; tests/test_floor_watched.py checks that every refused shape starts Python): a watched name given a value
  # (an assignment, an append, an array element, a default expansion, an arithmetic one), a builtin that sets one or
  # exports a name a substitution gives, allexport, set -a, PowerShell's env: provider and .NET's Environment. Read on
  # the text and on it with quotes, escaping backslashes, backticks and cmd's carets dropped (BRAIN_HO''ME=).
  local wvar='(brain_[a-z0-9_]+|git_[a-z0-9_]+|home|userprofile|xdg_config_home|bash_env|shellopts|bashopts|path|claude_config_dir|claude_plugin_root|claude_brain_dir|claude_project_dir)'
  local edge='(^|[^A-Za-z0-9_-]|\\[nrt])' gap='([[:space:]]|\\[nrt])'
  local envset='(^|[^A-Za-z0-9_]|\\[nrt])'"$wvar"'(\[[^]]*\])?\+?=|\$\{'"$wvar"'|\(\('"$gap"'*'"$wvar"'|'"$edge"'(export|declare|typeset)'"$gap"'[^|;&]*('"$wvar"'|[$(`])|'"$edge"'(readonly|read|for|select|getopts|mapfile|readarray)'"$gap"'[^|;&]*'"$wvar"'|printf'"$gap"'+-v|allexport|'"$edge"'set'"$gap"'[^|;&]*-[A-Za-z]*a|env:|environment|\$'"'"
  # (and any ANSI-C string, $'...', whose escapes may spell a name: brain/floorenv.py's unescaped reads it)
  local eplain=${text//'\"'/}
  eplain=${eplain//\\\\/}; eplain=${eplain//"'"/}; eplain=${eplain//'`'/}; eplain=${eplain//^/}
  shopt -s nocasematch
  [[ $text =~ $envset || $eplain =~ $envset ]] && { shopt -u nocasematch; return 0; }
  [[ $rest =~ $writers || $rest =~ $owner_power || ( -n $plain && $plain =~ $owner_power ) || ( -n $clis && $rest =~ $node_clis ) ]] && found=0 || found=1
  # the search guard's programs (brain/guards.py: check_search; find is a writer already) with a root of the machine
  # or of a drive named (/, /*, C:\, PowerShell's \ and \* (the current drive's root: \\ in the JSON), Git Bash's /c,
  # WSL's /mnt/c; bare, quoted, after = or :, so R=/ too), a path the Python may resolve to one (/., //, .., ..\ and
  # \.. in either separator), or the call's folder one (a cd / names it too)
  local searchers="$before"'(grep|egrep|fgrep|ggrep|rgrep|rg|ag|ack|ack-grep|fd|fdfind|bfs|gfind|tree|ls|get-childitem|gci|childitem|dir|where)([^A-Za-z0-9_-]|$)'
  # (a root's word: separators, then dot parts and separators in any number, then an optional *: /, //, /./, \.\, \.\*)
  local sep='(/|\\\\)' dots='(\.+(/|\\\\)*)*\*?'
  local rootword='(^|[^[:alnum:]_.~$-]|\\")('"$sep"'+'"$dots"'|/(mnt/|cygdrive/)?[a-z]'"$sep"'*'"$dots"'|[a-z]:'"$sep"'*'"$dots"')(\\"|'"'"'|[[:space:]]|\\[nrt]|[;&|)<>{]|$)'
  local rootish='(^|[/[:space:]'"'"'=:]|\\"|\\\\)\.\.(/|\\\\|\\"|'"'"'|[[:space:]]|[;&|)<>{]|$)'
  local rootcwd='"cwd"[[:space:]]*:[[:space:]]*"(/|[a-z]:(\\\\|/)*|/[a-z]/?)"'
  [[ $found = 1 && $rest =~ $searchers && ( $rest =~ $rootword || $rest =~ $rootish || $2 =~ $rootcwd ) ]] && found=0
  shopt -u nocasematch
  return $found
}

# no_command JSON: whether the call is a Monitor that runs no command (it opens a WebSocket): its description and its
# address are no shell text. Both keys are read unescaped, so no text inside a string stands for them.
no_command() {
  local monitor='"tool_name"[[:space:]]*:[[:space:]]*"Monitor"'
  local command='"command"[[:space:]]*:'
  [[ $1 =~ $monitor && ! $1 =~ $command ]]
}

# commits_or_pushes KIND JSON: whether a shell command names git, then commit or push (any case, any path or quote
# around git, any option between): what the public and secrets checks judge, refused when they cannot run. Wider than
# the guards on purpose (git log --grep push is caught too): it only ever runs while the guards are broken.
commits_or_pushes() {
  [ "$1" = "shell" ] && ! no_command "$2" || return 1
  local command='"command"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)"' text=$2 found
  [[ $2 =~ $command ]] && text=${BASH_REMATCH[1]}
  local edge='(^|[^A-Za-z0-9_.-]|\\[nrt])'
  local gitcp="${edge}git(\.exe)?([^A-Za-z0-9_.-]|\\\\[nrt])(.*([^A-Za-z0-9_-]|\\\\[nrt]))?(commit|push)([^A-Za-z0-9_-]|$)"
  # what git SUB --continue commits, cut short as git allows, and am's -r and --resolved
  local cont="${edge}git(\.exe)?([^A-Za-z0-9_.-]|\\\\[nrt])(.*([^A-Za-z0-9_-]|\\\\[nrt]))?((merge|rebase|cherry-pick|revert|am)([^A-Za-z0-9_-]|\\\\[nrt])(.*([^A-Za-z0-9_-]|\\\\[nrt]))?--co(n[a-z]*)?|am([^A-Za-z0-9_-]|\\\\[nrt])(.*([^A-Za-z0-9_-]|\\\\[nrt]))?(-[a-z0-9]*r[a-z0-9]*|--resolved?))([^A-Za-z0-9_-]|$)"
  shopt -s nocasematch
  [[ $text =~ $gitcp || $text =~ $cont ]] && found=0 || found=1
  shopt -u nocasematch
  return $found
}

# proof_write KIND JSON: whether the call writes a proof of the brain's home (a green public check's stamp, a review's, a
# merge check's, a cache a guard answers from): an edit whose path names one, or a shell command that names one, or a
# folder that holds some (proof_near), and a program that writes, or a > that is no discard. Refused when the guards cannot judge it (no Python that imports brain,
# out of time), as brain/stampguard.py's named; wider than the guards on purpose.
proof_write() {
  local field=command text found=1 kept
  [ "$1" = "edit" ] && field='(file_path|notebook_path)'
  [[ $1 == shell || $1 == edit ]] || return 1
  local value='"'"$field"'"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)"'
  [[ $2 =~ $value ]] || return 1
  if [ "$1" = "edit" ]; then text=${BASH_REMATCH[2]}; else text=${BASH_REMATCH[1]}; fi
  if [ "$1" = "edit" ]; then
    shopt -s nocasematch
    [[ $text =~ $proof_names ]] && found=0
    shopt -u nocasematch
    return $found
  fi
  proof_near "$text" || return 1
  drop_discards "$text" "$2"
  text=$kept
  local writers='>|(^|[^a-z0-9_.-]|\\[nrt])(rm|rmdir|unlink|shred|tee|touch|mkdir|truncate|mv|cp|ln|install|rsync|scp|chmod|chown|sed|perl|ruby|php|node|python[0-9.]*|py|awk|gawk|dd|tar|bsdtar|unzip|7za?|patch|curl|wget|find|xargs|git|bash|sh|zsh|pwsh|powershell|cmd|mklink|subst|robocopy|xcopy|copy|move|del|erase|rd|ri|md|ni|sc|ac|clc|cpi|mi|rni|ren|(set|add|clear)-content|out-file|tee-object|export-[a-z]+|(new|remove|rename|copy|move)-item|expand-archive|new-psdrive)([^a-z0-9_-]|$)|\[(system\.)?io\.|\.(moveto|copyto|replace|delete)[[:space:]]*\('
  shopt -s nocasematch
  [[ $text =~ $writers ]] && found=0
  shopt -u nocasematch
  return $found
}

# owner_gesture KIND JSON: whether a shell command names a gesture of the owner-only registry (brain/gestures.py's
# GESTURES, a line of `always` below for each, and what decrypts, T05; under config.json guards.owner_strict also the
# lines of `strict`): what
# guard.py's protected refuses on an internal error or out of time (T29), refused
# here too when the Python cannot run or is stopped at the backstop. Read on the text and on it with quotes and
# escapes dropped, any case; wider than the guards on purpose (it only ever runs while they cannot judge the call):
# tests/test_guard_error_fail_closed.py checks it against every gesture of the registry.
owner_gesture() {
  [ "$1" = "shell" ] && ! no_command "$2" || return 1
  local command='"command"[[:space:]]*:[[:space:]]*"(([^"\\]|\\.)*)"' text=$2 plain found=1
  [[ $2 =~ $command ]] && text=${BASH_REMATCH[1]}
  plain=${text//'\"'/}; plain=${plain//\\\\/}; plain=${plain//"'"/}; plain=${plain//'`'/}
  local e='([^A-Za-z0-9_-]|$)' b='(^|[^A-Za-z0-9_.-]|\\[nrt])' s='[^|;&]*'
  local always="usage$s[^A-Za-z0-9_-]allow$e|"
  always+="handover$s[^A-Za-z0-9_-]root$e|"
  always+="schedule$s[^A-Za-z0-9_-]install$s[[:space:]]--a|"
  always+="night$s[^A-Za-z0-9_-]run$s[[:space:]]--a|"
  always+="brain$s[^A-Za-z0-9_-]launch$s[[:space:]]--a|"
  always+="otel-headers|"
  always+="vault$s[^A-Za-z0-9_-](open|drill)$e|"
  always+="blob$s[^A-Za-z0-9_-]get$e|"
  always+="vault$s[^A-Za-z0-9_-]reseal$s[[:space:]]--(a|i)|"
  always+="secrets$s[^A-Za-z0-9_-](env|import)$e|"
  always+="secrets$s[^A-Za-z0-9_-]reseal$s[[:space:]]--a|"
  always+="release$s[^A-Za-z0-9_-](tag|apply)$e|"
  always+="${b}task$s[^A-Za-z0-9_-](add|done|defer)$e|"
  always+="brain$s[^A-Za-z0-9_-]owner$s[^A-Za-z0-9_-](set|pushback)$e|"
  always+="install\.ps1$s[[:space:]][-–—]a|"
  always+="${b}(r?age|gpg2?|sops)(\.exe)?([[:space:]]|\\\\[nrt])($s[[:space:]])?(-d|--decr[a-z-]*|decrypt|exec-env|exec-file)$e|"
  always+="secret-tool$s[[:space:]](lookup|search)$e|"
  always+="systemd-creds$s[[:space:]]decrypt$e|"
  always+="security$s[[:space:]]find-(generic|internet)-password|"
  always+="${b}get-(secret|storedcredential)$e"
  local strict="vault$s[^A-Za-z0-9_-]device$s[^A-Za-z0-9_-](init|forget-previous)$e|"
  strict+="${b}brain$s[^A-Za-z0-9_-](update$e|uninstall$s[[:space:]]--a)|"
  strict+="queue$s[^A-Za-z0-9_-]apply$e"
  shopt -s nocasematch
  if [[ $text =~ $always || $plain =~ $always ]]; then
    found=0
  elif [[ $text =~ $strict || $plain =~ $strict ]] && owner_strict_on; then
    found=0
  fi
  shopt -u nocasematch
  return $found
}

# owner_strict_on: whether config.json's guards.owner_strict is on, read once (a subshell and awk) and kept.
owner_strict=
owner_strict_on() {
  if [ -z "$owner_strict" ]; then
    owner_strict=0
    declare -F brain_config >/dev/null && [ -n "$(floor_setting "$(brain_config "${root:-}")" owner_strict guards)" ] &&
      owner_strict=1
  fi
  [ "$owner_strict" = 1 ]
}

# scheduled_tool KIND JSON: whether the call is the desktop app's scheduled-tasks tool (brain/guards.py's
# SCHEDULED_TOOL: create or update), a scheduled task being the owner's alone: refused when the guards cannot judge it.
scheduled_tool() {
  [ "$1" = "tool" ] || return 1
  local tool='"tool_name"[[:space:]]*:[[:space:]]*"mcp__[^"]*scheduled[-_]?tasks?__(create|update)_scheduled_task"'
  [[ $2 =~ $tool ]]
}

# refuse_cannot_run WHY: the refusal of a commit, a --continue or a push while the guards cannot run, one JSON line on
# stdout.
refuse_cannot_run() {
  local why=${1//\\/\\\\}
  why=${why//\"/\\\"}
  printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"brain guard: the guards cannot run (%s), so the public and secrets checks refuse git commit, git merge|rebase|cherry-pick|revert|am --continue and git push: run brain update (or the installer, install.ps1 -Apply), then retry. The SessionStart health says the same."}}\n' "$why"
}

# refuse_floor WHY: while the locked floor is on, every call the guards cannot judge is refused (fail closed).
refuse_floor() {
  local why=${1//\\/\\\\}
  why=${why//\"/\\\"}
  printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"brain guard: the locked floor is on (config.json floor) and the guards cannot run (%s), so they refuse every call they would judge: run brain update (or the installer, install.ps1 -Apply), then retry."}}\n' "$why"
}

# session_tool KIND JSON WHY: while the guards cannot run, the desktop app's Remote Control and permission-mode tools
# are refused and its archive_session asks the owner's card: the owner's
# allow rules lift the app's card on set_remote_control and archive_session, which only the guard bounds. One JSON line
# on stdout, or nothing (exit 1) for any other call.
session_tool() {
  [ "$1" = "tool" ] || return 1
  local settings='"tool_name"[[:space:]]*:[[:space:]]*"mcp__[^"]*__set_(remote_control|session_permission_mode)"'
  local archive='"tool_name"[[:space:]]*:[[:space:]]*"mcp__ccd_session_mgmt__archive_session"'
  local why=${3//\\/\\\\}
  why=${why//\"/\\\"}
  if [[ $2 =~ $settings ]]; then
    printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"brain guard: the guards cannot run (%s), so a session'"'"'s Remote Control and permission mode are refused: run brain update (or the installer, install.ps1 -Apply)."}}\n' "$why"
  elif [[ $2 =~ $archive ]]; then
    printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"ask","permissionDecisionReason":"brain guard: the guards cannot run (%s), so archive_session asks the owner'"'"'s card: run brain update (or the installer, install.ps1 -Apply)."}}\n' "$why"
  else
    return 1
  fi
}

# out_of_time KIND JSON SECONDS: the backstop's decision when guard.py did not finish in time (run_guard), the fail
# modes of brain/guards.py's soft deadlines (DEADLINE_FAIL): while the locked floor is
# on (floor_on), every call is refused; a session's Remote Control and permission mode, the scheduled-tasks tool, and a
# shell command that names git and commit or push (commits_or_pushes) or an owner's gesture (owner_gesture, T29) are
# refused (out of time, retry); archive_session asks the owner's card;
# any other call gets nothing and goes through, as a harness kill lets it. config.json guards.deadline_fail is not
# read here (bash reads no config but the floor's): a category it tightens fails closed at the Python's deadline only.
# One JSON line on stdout, or nothing.
out_of_time() {
  # every settings tool the guard's hook entry takes (hooks.json: set_setting too, whose security keys guards.py's
  # session_setting reads; bash cannot tell its keys apart, so all are refused here)
  local settings='"tool_name"[[:space:]]*:[[:space:]]*"mcp__[^"]*__set_(remote_control|session_permission_mode|setting)"'
  local archive='"tool_name"[[:space:]]*:[[:space:]]*"mcp__ccd_session_mgmt__archive_session"'
  local took="the guard did not finish within ${3}s (guard.sh's backstop, BRAIN_GUARD_KILL_S)"
  if [ "${floor:-}" = unknown ]; then   # primed: the floor's reads did not finish in time
    printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"brain guard: out of time, retry: %s, and the locked floor could not be read in time, so no call is let through unchecked. Retry it: the next run is usually faster."}}\n' "$took"
  elif declare -F floor_on >/dev/null && floor_on; then
    printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"brain guard: out of time, retry: %s, and while the locked floor is on no call is let through unchecked. Retry it: the next run is usually faster."}}\n' "$took"
  elif [ "$1" = "tool" ] && [[ $2 =~ $archive ]]; then
    printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"ask","permissionDecisionReason":"brain guard: out of time: %s, so archive_session asks the owner'"'"'s card."}}\n' "$took"
  elif { [ "$1" = "tool" ] && [[ $2 =~ $settings ]]; } || scheduled_tool "$1" "$2" || commits_or_pushes "$1" "$2" ||
       owner_gesture "$1" "$2" || proof_write "$1" "$2"; then
    printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"brain guard: out of time, retry: %s, and a commit, a push, an owner'"'"'s gesture, a scheduled task, a session'"'"'s security setting or a write into the proofs of the brain'"'"'s home is not let through unchecked. Retry it: the next run is usually faster (brain perf --categories shows the slow runs)."}}\n' "$took"
  fi
  return 0
}

# prime_decision KIND: out_of_time's reads started ahead, beside the Python, in a process substitution on run_guard's
# $pf: the locked floor (floor_on) and, for a shell call, guards.owner_strict (owner_strict_on), each a subshell and
# awk that a loaded Windows machine takes seconds to fork (3.5 s seen). One line, "FLOOR STRICT" (0 or 1 each).
prime_decision() {
  exec {pf}< <(exec 2>/dev/null; f=0 s=0
    if declare -F floor_on >/dev/null && floor_on; then f=1; fi
    if [ "$1" = "shell" ] && owner_strict_on; then s=1; fi
    printf '%s %s\n' "$f" "$s") || pf=
}

# primed: prime_decision's answer kept (floor, owner_strict), waited for until DECIDE_BY seconds after this script's
# first line, a second under hooks.json's 30 s; not there by then, the floor is unknown and owner_strict on: everything
# refused, as brain.guards.fail_mode does with a floor it cannot read, never a decision past the harness's kill (which
# lets the call through unjudged).
DECIDE_BY=29
primed() {
  local f= s= left t
  [ -n "${pf:-}" ] || return 0
  left=${EPOCHREALTIME//[.,]/}
  left=$((DECIDE_BY * 1000000 - (10#$left - 10#${brain_t0//[.,]/})))
  [ "$left" -gt 1000 ] || left=1000
  printf -v t '%d.%06d' $((left / 1000000)) $((left % 1000000))
  IFS=' ' read -r -t "$t" -u "$pf" f s
  if [[ $f == [01] && $s == [01] ]]; then floor=$f owner_strict=$s; else floor=unknown owner_strict=1; fi
  exec {pf}<&-
  pf=
}

# read_until SECONDS: the Python's output read until SECONDS after this script's first line (brain_t0; 1 ms at
# least), added to $out; read's status in $st (over 128: timed out, what was read kept). Uses run_guard's $fd.
read_until() {
  local more= left t
  left=${EPOCHREALTIME//[.,]/}
  left=$(($1 * 1000000 - (10#$left - 10#${brain_t0//[.,]/})))
  [ "$left" -gt 1000 ] || left=1000
  printf -v t '%d.%06d' $((left / 1000000)) $((left % 1000000))
  IFS= read -r -d '' -t "$t" -u "$fd" more
  st=$?
  out+=$more
}

# run_guard KIND: guard.py on the hook's JSON ($input), its output printed and its status returned; stopped at the
# backstop: BRAIN_GUARD_KILL_S (28) seconds after this script's first line, under
# hooks.json's 30 s timeout and past the Python's own deadlines (brain/guards.py, at most DEADLINE_MAX_S: 24 s), for
# what the Python cannot bound (its start, its imports, a stuck process). Then a complete line the Python wrote stands
# (its own out-of-time decision), else out_of_time decides; timed_out is set either way and the status is 0. The
# Python runs in a process substitution read with read -t, builtins otherwise (~15 ms over a plain run on Windows).
# A Python still running DECIDE_S (8) seconds before the backstop has out_of_time's reads started then, beside it
# (prime_decision), the Python's output still read meanwhile: made after the kill, their forks took the decision
# seconds past it on a loaded machine, past hooks.json's 30 s, where the harness lets
# the call through unjudged.
DECIDE_S=8
timed_out=
run_guard() {
  local fd pf= pid out= st=129 kill_s=${BRAIN_GUARD_KILL_S:-28}
  [[ $kill_s =~ ^[0-9]{1,4}$ ]] && kill_s=$((10#$kill_s)) || kill_s=28  # 08 is decimal; 20 digits would overflow
  ((kill_s >= 1 && kill_s <= 29)) || kill_s=28  # under hooks.json's 30 s; 0 would time every run out at once
  : "${brain_t0:=$EPOCHREALTIME}"  # set by common.sh; its own start when common.sh could not be read
  # a bash before 4.4 (macOS's /bin/bash 3.2) has no {fd} redirection, nor wait on a process substitution, and no
  # EPOCHREALTIME before 5.0: the Python runs unbounded there, as before
  if ((BASH_VERSINFO[0] < 5)) || [ -z "$brain_t0" ] || ! exec {fd}< <(exec 2>/dev/null; BRAIN_HOOK_T0=$brain_t0 exec "$brain_py" -X utf8 -I "$root/hooks/guard.py" "$1" <<<"$input"); then
    BRAIN_HOOK_T0=$brain_t0 "$brain_py" -X utf8 -I "$root/hooks/guard.py" "$1" <<<"$input" 2>/dev/null  # unbounded, as before
    return
  fi
  pid=$!
  ((kill_s > DECIDE_S)) && read_until $((kill_s - DECIDE_S))
  if [ "$st" -gt 128 ]; then
    prime_decision "$1"
    read_until "$kill_s"
  fi
  if [ "$st" -gt 128 ]; then
    timed_out=1
    kill "$pid" 2>/dev/null  # not waited for: the decision goes out now
    exec {fd}<&-
    if [[ $out == *$'\n' ]]; then printf '%s' "$out"; else primed; out_of_time "$1" "$input" "$kill_s"; fi
    [ -z "$pf" ] || exec {pf}<&-
    return 0
  fi
  exec {fd}<&-
  [ -z "$pf" ] || exec {pf}<&-
  printf '%s' "$out"
  wait "$pid"
}

[ "${BASH_SOURCE[0]}" = "$0" ] || return 0
# A locked machine (brain floor lock) runs the guard's system copy from Claude Code's managed settings, whose
# allowManagedHooksOnly keeps this plugin hook from running at all; where they are not in force (an HKLM policy or
# server-managed settings come first: Claude Code's managed sources are first-wins), this copy still judges (round 8).
root="${CLAUDE_PLUGIN_ROOT:-${BASH_SOURCE[0]%[!A-Za-z0-9._-]*}/..}"
IFS= read -r -d '' input  # the hook's JSON, without $(cat)'s fork
needs_python "${1:-}" "$input" || { selftime_bash "hook guard ${1:-} [bash]" 0 prefilter; exit 0; }

home="${BRAIN_HOME:-${USERPROFILE:-$HOME}/.brain}"
# floor_on: whether config.json's locked floor is on (floor.refuse or floor.only, brain/floor.py), or the machine has
# a lock file (brain floor lock: <ProgramData>/Brain or /etc/brain, which a session cannot remove), read only when the
# guard cannot judge the call or would run PATH's Python: then it fails closed.
# With BRAIN_CONFIG set, the config.json found without it counts too (brain/config.py's anchored): BRAIN_CONFIG never
# lowers the floor.
floor=
floor_on() {
  if [ -z "$floor" ]; then
    local c d
    c=$(brain_config "$root")
    floor=0
    [ -n "$(floor_setting "$c" refuse)$(floor_setting "$c" only)" ] && floor=1
    if [ -n "${BRAIN_CONFIG:-}" ]; then
      c=$(BRAIN_CONFIG= brain_config "$root")
      [ -n "$(floor_setting "$c" refuse)$(floor_setting "$c" only)" ] && floor=1
    fi
    for d in "${PROGRAMDATA:-C:/ProgramData}/Brain" C:/ProgramData/Brain /etc/brain; do
      [ -e "$d/floor-lock.json" ] && floor=1
    done
  fi
  [ "$floor" = 1 ]
}
# may_run: whether the Python brain_python chose may judge the call: <BRAIN_HOME>/venv's or BRAIN_PYTHON's always,
# PATH's only while the floor is off (a session could have put another python3 first on PATH).
path_py=
may_run() {
  case $brain_py in "$home/venv/"*) return 0 ;; esac
  [ -n "${BRAIN_PYTHON:-}" ] && [ "$brain_py" = "$BRAIN_PYTHON" ] && return 0
  path_py=1
  ! floor_on
}
brain_py=
brain_python "${BRAIN_PYTHON:-}" "$home/venv/Scripts/python.exe" "$home/venv/bin/python" python3 python && may_run && run_guard "${1:-}" && { [ -n "$timed_out" ] && selftime_bash "hook guard ${1:-} [out of time]" 0 out-of-time; exit 0; }
rc=$?  # the failed step's status: Python's own when it ran (a run killed under it, which bash outlived, is not 1)
[ "$rc" -gt 0 ] 2>/dev/null || rc=1
# here no Python was found, or the one found failed: guard.py's main never fails, so it could not import brain
why="no Python 3 found (BRAIN_PYTHON, <BRAIN_HOME>/venv, python3, python)"
[ -n "$brain_py" ] && why="$brain_py cannot import brain"
[ -n "$path_py" ] && floor_on && why="only PATH's $brain_py was found, not <BRAIN_HOME>/venv's"
[ -n "$brain_py" ] && [ "$brain_py" = "${BRAIN_PYTHON:-}" ] && why="$why; BRAIN_PYTHON chose it: fix or unset BRAIN_PYTHON"
selftime_bash "hook guard ${1:-} [cannot run]" "$rc" cannot-run
if floor_on; then refuse_floor "$why"; exit 0; fi
session_tool "${1:-}" "$input" "$why" && exit 0
commits_or_pushes "${1:-}" "$input" && { refuse_cannot_run "$why"; exit 0; }
if owner_gesture "${1:-}" "$input" || scheduled_tool "${1:-}" "$input"; then   # T29: the owner's, never unjudged
  why=${why//\\/\\\\}; why=${why//\"/\\\"}
  printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"brain guard: the guards cannot run (%s), so an owner'"'"'s gesture or a scheduled task is refused: run brain update (or the installer, install.ps1 -Apply), then retry, or run it in your own terminal."}}\n' "$why"
elif proof_write "${1:-}" "$input"; then
  why=${why//\\/\\\\}; why=${why//\"/\\\"}
  printf '{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"brain guard: the guards cannot run (%s), so a write into the proofs of the brain'"'"'s home (its stamps, the guards'"'"' caches) is refused: run brain update (or the installer, install.ps1 -Apply), then retry."}}\n' "$why"
fi
exit 0
