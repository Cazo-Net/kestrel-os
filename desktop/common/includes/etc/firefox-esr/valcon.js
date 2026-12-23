// Show the bookmarks bar, where Valcon's website and documentation are. The user can hide it.
pref("browser.toolbars.bookmarks.visibility", "always");

// Open straight to an empty page the first time. Firefox would load its welcome tour and its
// privacy page before it is ready to use.
pref("browser.aboutwelcome.enabled", false);
pref("datareporting.policy.firstRunURL", "");

// Send no usage data to Mozilla, which also saves the message about it at the second start.
pref("datareporting.healthreport.uploadEnabled", false);
pref("datareporting.policy.dataSubmissionEnabled", false);

// Valcon's look: the desktop's own colors, and a style sheet that valcon.cfg loads.
pref("browser.theme.native-theme", true);
pref("general.config.filename", "valcon.cfg");
pref("general.config.obscure_value", 0);
pref("general.config.sandbox_enabled", false); // or valcon.cfg can't load the sheet
