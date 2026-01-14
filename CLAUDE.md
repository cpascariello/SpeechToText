# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is a Python-based audio transcription tool that uses OpenAI's GPT-4o transcription API with speaker diarization to convert audio/video files to text. It automatically extracts audio from video files, processes all audio files, identifies different speakers, and writes formatted transcripts with speaker labels and timestamps to an output directory.

## Setup and Commands

```bash
# Initial setup (first time only)
python3 -m venv .
source bin/activate
pip install -r requirements.txt

# Activate virtual environment (subsequent runs)
source bin/activate

# Run transcription
python3 main.py

# Test mode (extract audio only, no transcription)
TEST_MODE=true python3 main.py
```

## Prerequisites

- **Python 3.11+**: Virtual environment in `bin/`
- **requirements.txt**: Contains OpenAI SDK v2.15.0+ and python-dotenv
- **ffmpeg**: Required for audio extraction and automatic splitting of large files
- **OpenAI API key**: Set in `.env` file with access to GPT-4o models

## Environment Variables (.env)

```
ASSET_INPUT_DIR=/path/to/input/audio
ASSET_OUTPUT_DIR=/path/to/output/
OPENAI_API_KEY=your-api-key

# Optional: Video input directory (defaults to assets/video/)
VIDEO_INPUT_DIR=/path/to/video/input

# Optional: Test mode - set to "true" to stop after extraction (no transcription)
TEST_MODE=false
```

## Usage Workflow

1. **Place video files** in `assets/video/` directory (.mp4, .webm, .avi, .mov)
2. **Run the script** - it will automatically:
   - Archive existing WAV files to `assets/audio/_old/`
   - Extract audio from videos to `assets/audio/` (mono, 16kHz)
   - Transcribe all audio files with speaker diarization
   - Move successfully transcribed videos to `assets/video/_old/`
3. **Find transcripts** in the output directory as `OUTPUT-{filename}.txt`

The script uses these settings for audio extraction: `-ac 1 -ar 16000 -vn` (mono, 16kHz sample rate)

## Architecture

Single-file application (`main.py`) with utility functions and a 4-phase main workflow:

**Utility Functions:**
- `load_config()`: Loads environment variables from `.env`, auto-configures video directory
- `ensure_directory_exists()`: Creates directories as needed
- `get_video_extensions()`: Returns supported video formats (.mp4, .webm, .avi, .mov)
- `is_video_file()`: Checks if file is a supported video format (case-insensitive)
- `move_file_to_archive()`: Moves files to _old subdirectories with timestamp conflict resolution
- `move_existing_audio_files()`: Archives existing WAV files
- `extract_audio_from_video()`: Extracts audio using ffmpeg with standardized settings
- `split_audio_if_needed()`: Automatically splits files >25MB into chunks using ffmpeg
- `format_transcript_with_speakers()`: Groups consecutive segments by speaker with timestamps

**Main Workflow (4 Phases):**
1. **Phase 1 - Archive Audio**: Move existing WAV files to `assets/audio/_old/`
2. **Phase 2 - Extract Video**: Extract audio from video files in `assets/video/` to `assets/audio/`
3. **Phase 3 - Transcribe**: Process all WAV files with OpenAI's diarization API
4. **Phase 4 - Archive Video**: Move successfully transcribed videos to `assets/video/_old/`

## Key Behavior

- **Video files** are read from `assets/video/` (or VIDEO_INPUT_DIR)
- **Audio files** are processed from `assets/audio/` (ASSET_INPUT_DIR)
- Supported video formats: .mp4, .webm, .avi, .mov (case-insensitive)
- Files >25MB are automatically split into chunks before transcription
- **All chunks are combined into a single output file** with continuous timestamps
- Output files are named `OUTPUT-{original_name}.txt`
- Videos are only archived after successful transcription (failed videos remain for retry)
- Uses OpenAI's `gpt-4o-transcribe-diarize` model with `diarized_json` response format
- **Test mode** available via `TEST_MODE=true` to stop after extraction (no API calls)

## Speaker Diarization

The tool automatically identifies different speakers in the audio and labels them as Speaker A, B, C, etc.

**Output Format:**
```
[HH:MM:SS] Speaker A:
First line of text from Speaker A
Second line of text from Speaker A
More continuous text from Speaker A

[HH:MM:SS] Speaker B:
First line of text from Speaker B
Second line from Speaker B

[HH:MM:SS] Speaker A:
Speaker A speaking again
```

**Key Features:**
- Consecutive segments from the same speaker are grouped together
- Only the first segment of each speaker block shows the timestamp
- Blank lines separate different speaker blocks for readability
- Timestamps are automatically adjusted when combining split audio files
