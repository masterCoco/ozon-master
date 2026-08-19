@echo off
setlocal
cd /d "%~dp0"

echo === Ozon Master Git Push ===
git rev-parse --is-inside-work-tree >nul 2>&1
if errorlevel 1 (
  echo [ERROR] This folder is not a git repository.
  pause
  exit /b 1
)

git remote get-url origin >nul 2>&1
if errorlevel 1 (
  set /p REPO_URL=Enter GitHub repo URL (e.g. https://github.com/masterCoco/ozon-master.git): 
  if "%REPO_URL%"=="" (
    echo [ERROR] No repo URL provided.
    pause
    exit /b 1
  )
  git remote add origin %REPO_URL%
  echo [OK] remote origin added.
) else (
  echo [OK] remote origin already exists:
  git remote get-url origin
)

echo Pushing branch 'main' and tags...
git push -u origin main --tags
if errorlevel 1 (
  echo [ERROR] Push failed. Check network / credentials.
  pause
  exit /b 1
)

echo [DONE] Pushed successfully.
pause
