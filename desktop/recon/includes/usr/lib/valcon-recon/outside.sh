#!/bin/sh
# Takes the place of valcon-recon, valcon-ai, valcon-vault and valcon-client in a workspace.
echo "${0##*/} runs outside the client's workspace. Open it from the Client mode window." >&2
exit 1
