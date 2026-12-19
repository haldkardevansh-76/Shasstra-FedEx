@echo off

REM SHASSTRA FEDEX - Push to GitHub

REM Check if in project directory
cd /d "%~dp0"

REM Initialize git if not already done
if not exist ".git" (
    echo Initializing git repository...
    git init
    git add .
    git commit -m "SHASSTRA FEDEX: AI Agentic Incident Investigation Framework v1.0"
    echo Repository initialized and committed.
)

REM Ask which GitHub account to use
echo.
echo Choose GitHub account:
echo 1) haldkardevansh-76 (active)
echo 2) Devansh-Kumar-Haldkar
echo.
set /p "choice=Enter choice (1 or 2): "

if "%choice%"=="1" (
    set "ACCOUNT=haldkardevansh-76"
    echo Using account: %ACCOUNT%
) else (
    set "ACCOUNT=Devansh-Kumar-Haldkar"
    echo Using account: %ACCOUNT%
)

REM Ask for repository name (default: shasstra-fedex)
echo.
set /p "repo_name=Enter GitHub repository name (default: shasstra-fedex): "
if "%repo_name%"=="" set "repo_name=shasstra-fedex"

REM Ask for repo visibility (public/private)
echo.
set /p "visibility=Enter visibility (public/private): "
if /i "%visibility%"=="public" (
    set "VISIBILITY=public"
) else (
    set "VISIBILITY=private"
)

REM Create remote URL based on account and repo
echo.
echo Creating remote repository on GitHub...

REM Note: This requires GitHub CLI (gh) installed and authenticated
echo You need GitHub CLI installed and authenticated for this to work.

REM Build the GitHub URL
echo Pushing to: github.com/%ACCOUNT%/%repo_name%.git
echo.

REM Option: Let user manually create repo and paste URL
choice /m "Create new repo on GitHub now? (Y/N)"
if errorlevel 2 (
    echo.
    echo Please go to GitHub and create a new repository:
    echo   - Account: %ACCOUNT%
    echo   - Repository name: %repo_name%
    echo   - Visibility: %VISIBILITY%
    echo   - Do not initialize with README
    echo.
    set /p "repo_url=Paste GitHub repo URL (e.g., https://github.com/%ACCOUNT%/%repo_name%.git): "
    git remote add origin "%repo_url"
) else (
    echo Creating repo via GitHub CLI...
    gh repo create %ACCOUNT%/%repo_name% --%VISIBILITY% --source=. --push
    if errorlevel 1 (
        echo Failed to create repo via CLI. Please create manually and run again.
        pause
    ) else (
        echo Repository created and pushed successfully!
    )
)

REM Final push
git branch -M main
git push -u origin main

if errorlevel 1 (
    echo Push failed. Check if you have write permissions.
    pause
) else (
    echo.
    echo ✅ Successfully pushed to GitHub!
    echo   Repository: github.com/%ACCOUNT%/%repo_name%
    echo   Branch: main
    echo.
    pause
)
