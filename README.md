<p align="left">
  <img src="/assets/icons/logo.png" alt="nyimbo logo" width="280"/>
</p>

# Know The Lyrics

# About
Nyimbo is a cross-platform Desktop Application for viewing song lyrics in real-time.


# Table of Contents
- [Installation](#graphical-user-interface-gui)
  - [Linux](#linux)
  - [Windows](#windows)

# How To Use
## Adding an Album
1. Open **Nyimbo** app

   <img width="1233" height="768" alt="image" src="https://github.com/user-attachments/assets/ab2714d3-14e6-4cac-8d4d-e5d1a140bf07" />

2. **Drag and drop** the **album folder** from your computer on the **playlist panel**

   <img width="1233" height="768" alt="image" src="https://github.com/user-attachments/assets/cdee8877-bcc0-4b74-bc6e-d5fac3249c28" />

3. **Expand** the **album** by **double clicking** it to view all songs

   <img width="1233" height="768" alt="image" src="https://github.com/user-attachments/assets/ce4db903-f8c4-4ed1-9a5c-6bf03955c1fa" />


## Editing Song Metadata
1. Click on the settings icon on the header

   <img width="1233" height="768" alt="image" src="https://github.com/user-attachments/assets/699f3cee-e842-4617-ae30-80d15b1bf35d" />

2. Edit the metadata and Save

## Uploading a Lyrics Video to YouTube
### Developer setup
1. In the [Google Cloud Console](https://console.cloud.google.com/), enable **YouTube Data API v3** and configure the OAuth consent screen.
2. Create an OAuth 2.0 Client ID for a **Desktop app** (and optionally a YouTube Data API v3 **API key**).
3. Connect your credentials using either option before building Nyimbo:
   - **Option A (Python placeholders):** Fill in `YOUTUBE_DATA_API_V3_KEY`, `YOUTUBE_OAUTH_CLIENT_ID`, `YOUTUBE_OAUTH_CLIENT_SECRET`, and `YOUTUBE_OAUTH_PROJECT_ID` in `config/youtube.py`.
   - **Option B (JSON file):** Save the downloaded OAuth JSON file as `config/youtube_oauth_client.json` (see `config/youtube_oauth_client.example.json` for the expected format). The build includes `config/youtube_oauth_client.json` when present; Git ignores this local file.
4. If the consent screen is in testing, add each tester's Google account as a test user. Complete any Google verification required before public release.

The desktop OAuth configuration is a public-client credential and can be extracted from a distributed app; do not treat it as a hidden secret. Each user still has to connect and authorize their own YouTube channel.

### Using Nyimbo
1. Click **YouTube** in the toolbar, choose **Connect YouTube channel...**, and approve access in the browser for the YouTube channel you want to connect.
2. Click **Templates** to preview the bright **Sunrise**, **Gallery**, and **Paper Bloom** video styles. Clicking **Record** also opens this gallery; choose a style and click **Start Recording with This Template**.
3. Once the recording finishes, choose **Export Video** to save an MP4 or **Upload to YouTube** to review the title, description, and visibility and upload directly to your connected channel.

The authorization token is stored in the user's application data. Uploads default to **Private**; choose Unlisted or Public in the upload dialog if desired.

## How To Enable Floating Lyrics
1. Click on **View** and Select **Floating Lyrics**

   <img width="1207" height="746" alt="Screenshot_20260810_170006" src="https://github.com/user-attachments/assets/3ddafeaf-0b63-40b9-9432-25d35dd234a0" />

2. Minimize the application and drag the lyrics based on the position you want

   <img width="1920" height="1080" alt="image" src="https://github.com/user-attachments/assets/b8e6e0e8-4ac8-48f0-8139-069796892743" />







