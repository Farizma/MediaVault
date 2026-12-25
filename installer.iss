; MediaVault setup: the standard Windows install wizard (Inno Setup 6).
; Build:  python build_installer.py   (makes dist\MediaVault with PyInstaller, then runs:  iscc /DAppVersion=x.y.z installer.iss)
;
; Where it installs: anywhere you choose. Setup starts without administrator rights (the default folder is your own
; %LOCALAPPDATA%\Programs\MediaVault Collector, no prompt). If you pick "Install for all users", or a folder you cannot write
; to (C:\Program Files, another drive's root, ...), it asks Windows for administrator permission (UAC) and carries on
; elevated with the folder you chose. Upgrades reuse the folder of the installed version.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#ifndef NumericVersion
  #define NumericVersion AppVersion
#endif

[Setup]
; never change AppId: it is how setup recognises an installed MediaVault (upgrades, uninstall)
AppId={{6F1C2D4E-8A3B-4C7D-9E21-5B0F7A9C3D18}
AppName=MediaVault Collector
AppVersion={#AppVersion}
AppVerName=MediaVault Collector {#AppVersion}
AppPublisher=Farizma
AppPublisherURL=https://github.com/Farizma/MediaVaultCollector
AppSupportURL=https://github.com/Farizma/MediaVaultCollector/issues
AppUpdatesURL=https://github.com/Farizma/MediaVaultCollector/releases
; numbers only: a beta is 2.0.0-beta.7
VersionInfoVersion={#NumericVersion}
DefaultDirName={autopf}\MediaVault Collector
DefaultGroupName=MediaVault Collector
; not the "Media Vault" Start menu folder of versions before 2.0.0
UsePreviousGroup=no
DisableDirPage=no
DisableProgramGroupPage=yes
UsePreviousAppDir=yes
; per-user by default; the first page offers "Install for all users", which elevates
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
LicenseFile=LICENSE
OutputDir=dist
OutputBaseFilename=MediaVault_v{#AppVersion}_setup
SetupIconFile=icon.ico
WizardImageFile=ui\brand\wizard-large.bmp
WizardSmallImageFile=ui\brand\wizard-small.bmp
UninstallDisplayIcon={app}\MediaVault.exe
UninstallDisplayName=MediaVault Collector
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "dist\MediaVault\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "LICENSE"; DestDir: "{app}"; Flags: ignoreversion

[InstallDelete]
; the shortcuts of versions before 2.0.0, when the app was called Media Vault
Type: files; Name: "{autodesktop}\Media Vault.lnk"
Type: files; Name: "{autoprograms}\Media Vault\Media Vault.lnk"
Type: files; Name: "{autoprograms}\Media Vault\Uninstall Media Vault.lnk"
Type: dirifempty; Name: "{autoprograms}\Media Vault"

[Icons]
Name: "{group}\MediaVault Collector"; Filename: "{app}\MediaVault.exe"
Name: "{group}\Uninstall MediaVault Collector"; Filename: "{uninstallexe}"
Name: "{autodesktop}\MediaVault Collector"; Filename: "{app}\MediaVault.exe"; Tasks: desktopicon; Check: DesktopIconNeeded

[Run]
Filename: "{app}\MediaVault.exe"; Description: "Start MediaVault Collector"; Flags: nowait postinstall skipifsilent
; an update from inside MediaVault runs setup with no wizard (/VERYSILENT /RELAUNCH): start MediaVault again after,
; as the person who asked for it (not as administrator, when an all-users copy needed elevation)
Filename: "{app}\MediaVault.exe"; Flags: nowait runasoriginaluser; Check: RelaunchAfterUpdate

[Registry]
; MediaVault itself writes its "Open with" entries (Settings › Privacy & Services › Integrations); uninstalling removes them.
; dontcreatekey: setup never adds them, it only cleans them up.
Root: HKCU; Subkey: "Software\Classes\MediaVault.Video"; Flags: uninsdeletekey dontcreatekey
Root: HKCU; Subkey: "Software\Classes\.mp4\OpenWithProgids"; ValueType: none; ValueName: "MediaVault.Video"; Flags: uninsdeletevalue dontcreatekey
Root: HKCU; Subkey: "Software\Classes\.mkv\OpenWithProgids"; ValueType: none; ValueName: "MediaVault.Video"; Flags: uninsdeletevalue dontcreatekey
Root: HKCU; Subkey: "Software\Classes\.avi\OpenWithProgids"; ValueType: none; ValueName: "MediaVault.Video"; Flags: uninsdeletevalue dontcreatekey

[UninstallDelete]
; things MediaVault downloads into its own folder after install (video engines, shader)
Type: filesandordirs; Name: "{app}\bin"

[Code]
var
  Relaunched: Boolean;

// MediaVault's own updater passes /RELAUNCH with /VERYSILENT.
function RelaunchAfterUpdate: Boolean;
begin
  Result := WizardSilent and (Pos('/RELAUNCH', Uppercase(GetCmdTail)) > 0);
end;

// One desktop shortcut, never two. An all-users copy puts it on the shared (Public) desktop, a per-user copy on
// your own. A per-user install or update leaves it out when the shared desktop already has one.
function DesktopIconNeeded: Boolean;
begin
  Result := IsAdminInstallMode or not FileExists(ExpandConstant('{commondesktop}\MediaVault Collector.lnk'));
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  // tidy a second shortcut an earlier update left on your own desktop (it ran in the other install mode)
  if (CurStep = ssPostInstall) and FileExists(ExpandConstant('{commondesktop}\MediaVault Collector.lnk')) then
    DeleteFile(ExpandConstant('{userdesktop}\MediaVault Collector.lnk'));
end;

// The nearest folder of Path that exists (setup creates the rest).
function ExistingParent(Path: String): String;
begin
  Result := RemoveBackslashUnlessRoot(Path);
  while (Result <> '') and not DirExists(Result) do
  begin
    if Result = ExtractFileDrive(Result) then begin Result := ''; Exit; end;
    Result := ExtractFileDir(Result);
  end;
end;

// Can this user create files there without administrator rights?
function CanWriteTo(Path: String): Boolean;
var
  Base, Probe: String;
begin
  Base := ExistingParent(Path);
  if Base = '' then begin Result := False; Exit; end;
  Probe := AddBackslash(Base) + 'mv-setup-' + IntToStr(Random(1000000)) + '.tmp';
  Result := SaveStringToFile(Probe, 'x', False);
  if Result then DeleteFile(Probe);
end;

// The folder needs administrator rights and this setup does not have them: start setup again elevated
// (UAC prompt), for all users, in the folder chosen, and close this copy.
function NextButtonClick(CurPageID: Integer): Boolean;
var
  Code: Integer;
  Params: String;
begin
  Result := True;
  if (CurPageID = wpSelectDir) and (not WizardSilent) and (not IsAdminInstallMode) and (not CanWriteTo(WizardDirValue)) then
  begin
    if MsgBox('Installing to' + #13#10 + WizardDirValue + #13#10#13#10 +
              'needs administrator permission. Continue as administrator?', mbConfirmation, MB_YESNO) = IDYES then
    begin
      // Start setup again in "all users" mode: setup's own loader then asks Windows for administrator
      // permission (the same UAC prompt as "Run as administrator"). The verb is left empty on purpose:
      // "runas" from inside the wizard fails on some PCs, while the loader's own elevation always works.
      Params := '/ALLUSERS /DIR="' + WizardDirValue + '"';
      if ShellExec('', ExpandConstant('{srcexe}'), Params, '', SW_SHOW, ewNoWait, Code) then
      begin
        Relaunched := True;
        WizardForm.Close;
      end
      else
        MsgBox('Setup could not restart as administrator (' + SysErrorMessage(Code) + ').' + #13#10#13#10 +
               'Right-click the setup file and choose "Run as administrator", or pick a folder you can write to, such as' + #13#10 +
               ExpandConstant('{localappdata}') + '\Programs\MediaVault Collector', mbError, MB_OK);
    end;
    Result := False;
  end;
end;

// Closing because the elevated copy took over: no "Exit Setup?" question.
procedure CancelButtonClick(CurPageID: Integer; var Cancel, Confirm: Boolean);
begin
  if Relaunched then Confirm := False;
end;
