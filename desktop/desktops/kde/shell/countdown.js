.pragma library

// Every screen shows its own copy of the logout screen. Stopping the countdown on one stops it on all.
const timers = [];

function stop() {
    timers.forEach(timer => timer?.stop());
}
