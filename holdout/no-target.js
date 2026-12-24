// Preloaded as well, for one case only: the command line client then imports with no target notebook, as the desktop app does.
// The desktop app is never started here. Its menu calls this same library with destinationFolderId null (MenuBar.tsx, v3.5.1).
const Module = require('module');
const load = Module._load;
Module._load = function(name, ...rest) {
	const m = load.call(this, name, ...rest);
	if (/models\/Folder$/.test(name) && m.default) m.default.defaultFolder = async () => null;
	return m;
};
