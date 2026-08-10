# Developers Only
## Tools
### Linux
All the commands must be entered on the Terminal

## Windows 
All the commands must be entered on [Git Bash](https://git-scm.com/install/windows)

## VSCode 
The project folder should be accessed in [VScode](https://code.visualstudio.com/Download)

## Python 3.11.0
[Python](https://www.python.org/downloads/windows/) is needed in Windows for GitBash and VSCode.

## SSH Key Setup

````bash
ssh-keygen -t ed25519 -C "s0k0j4m3s@gmail.com"
````
````bash
cat ~/.ssh/id_ed25519.pub
````
1. Copy the full output (starts with ssh-ed25519).
2. Go to GitHub → Settings → SSH and GPG keys
3. Click “New SSH key”
4. Paste the public key
5. Give it a title (e.g., "Parrot OS")
6. Click “Add SSH key”

````bash
ssh -T git@github.com
````
````bash
git config --global user.email "s0k0j4m3s@gmail.com"
````
````bash
git config --global user.name "SokoJames"
````

## Initial Repository Setup

````bash
git init
````
````bash
git remote add origin git@github.com:sokojames/nyimbo.git
````
````bash
git add .
````
````bash
git commit -m "Initial commit — nyimbo v1.0.0 GUI"
````
````bash
git branch -M main
````
````bash
git checkout --ours .gitignore
````
````bash
git add .gitignore
````
````bash
git pull origin main --rebase
````
````bash
git push -u origin main
````

## Repository Download 
````bash
git clone git@github.com:sokojames/nyimbo.git
````

## Requirements
### Linux
````bash
python3 -m venv venv
````
````bash
source venv/bin/activate
````
````bash
pip install -r requirements.txt
````

### Windows
````bash
python -m venv venv
````
````bash
source venv/Scripts/activate
````
````bash
pip install -r requirements.txt
````

## Modules
If you encounter an error when installing miniaudio==1.57 in Python3 newer versions, use 

````bash
pip install git+https://github.com/irmen/pyminiaudio.git
````

## File Upload
````bash
git status
````
````bash
git pull origin main
````
````bash
git add .
````
````bash
git commit -m "You comment for a recent update"
````
````bash
git push -u origin main --force
````

## App Development
### Linux
#### Build
If the nyimbo_*_all.deb file already exists, you can remove it. For example,

````bash
rm nyimbo_1.0.0_all.deb
````

else

````bash
./build_linux.sh
````

#### Installation
````bash
dpkg -i nyimbo_1.0.0_all.deb
````

### Windows
#### Build
````bash
./build_windows.bat
````

##### Inno Setup
[Download](https://jrsoftware.org/isinfo.php) and install Inno Setup

**MANUAL INSTRUCTIONS (Two Options)**
1. Open Inno Setup Compiler
2. Open the installer script
3. Click **File** → **Open**
4. Navigate to your project folder (where **build_windows.bat** is)
5. Select **installer.iss**
6. Click **Open**
7. Click **Build** → **Compile** (or press Ctrl+F9)

Wait for compilation to finish. The installer will be in your dist folder .Find the installer at: dist\nyimbo-1.0.0-windows-installer.exe



