// Loaded before Joplin's command line client (node -r no-keychain.js .../bin/joplin).
// Joplin tests the macOS keychain on the first start of a new profile, which writes to it. This makes keytar absent.
const Module = require('module');
const load = Module._load;
Module._load = function(name, ...rest) {
	if (name === 'keytar') return null;
	return load.call(this, name, ...rest);
};
