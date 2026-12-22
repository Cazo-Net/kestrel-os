#!/bin/sh
# Run @COMMAND@ with the Ruby libraries that are packaged with it.
export BUNDLE_GEMFILE=/opt/metasploit-framework/Gemfile
export BUNDLE_APP_CONFIG=/opt/metasploit-framework/.bundle
exec bundle exec /opt/metasploit-framework/@COMMAND@ "$@"
