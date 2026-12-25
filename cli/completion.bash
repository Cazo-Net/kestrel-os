# The Tab key for the "valcon" command: its words first, then names of files.
_valcon() {
	COMPREPLY=()
	[ "$COMP_CWORD" = 1 ] || { [ "$COMP_CWORD" = 2 ] && [ "${COMP_WORDS[1]}" = help ]; } || return 0
	mapfile -t COMPREPLY < <(compgen -W "$(/usr/bin/valcon --words 2> /dev/null)" -- "${COMP_WORDS[COMP_CWORD]}")
}
complete -o default -F _valcon valcon
