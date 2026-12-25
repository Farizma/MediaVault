"""Media Vault's own version, and where its releases live. The release workflow builds from the tag v<VERSION>."""
VERSION = "1.5.15"
REPO = "Farizma/MediaVault"
# the repository moves to the new name after 2.0.0: installers from either address are accepted
REPOS = (REPO, "Farizma/MediaVaultCollector")
RELEASES_API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
SETUP_NAME = "MediaVault_v{version}_setup.exe"
