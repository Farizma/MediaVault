"""MediaVault Collector's own version, and where its releases live. The release workflow builds from this file; on the
beta and nightly branches it adds the build number: 2.1.0-beta.7."""
VERSION = "2.1.0"
REPO = "Farizma/MediaVaultCollector"
# installers are accepted from either address, so the repository can be renamed without breaking updates
REPOS = (REPO, "Farizma/MediaVault")
RELEASES_API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
SETUP_NAME = "MediaVault_v{version}_setup.exe"
