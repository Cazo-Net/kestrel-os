// Open straight to an empty page the first time. Firefox would load its welcome tour and its
// privacy page before it is ready to use.
pref("browser.aboutwelcome.enabled", false);
pref("datareporting.policy.firstRunURL", "");
