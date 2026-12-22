#!/bin/sh
# Takes the place of Valcon's own programs for clients in a workspace, see OUTSIDE in sealed.py.
echo "${0##*/} runs outside the client's workspace. Open it from the Client mode window or the launcher." >&2
exit 1
