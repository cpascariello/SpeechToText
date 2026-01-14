import os
import shutil
from datetime import datetime
from openai import OpenAI
from dotenv import load_dotenv

def load_config():
    load_dotenv()
    asset_input_dir = os.getenv("ASSET_INPUT_DIR")

    # Video input directory: defaults to sibling 'video' directory
    video_input_dir = os.getenv("VIDEO_INPUT_DIR")
    if not video_input_dir and asset_input_dir:
        # Default: assets/video/ if input is assets/audio/
        parent_dir = os.path.dirname(asset_input_dir)
        video_input_dir = os.path.join(parent_dir, "video")

    return {
        "asset_input_dir": asset_input_dir,
        "asset_output_dir": os.getenv("ASSET_OUTPUT_DIR"),
        "video_input_dir": video_input_dir,
        "openai_api_key": os.getenv("OPENAI_API_KEY"),
    }

def ensure_directory_exists(path):
    """
    Creates a directory if it doesn't exist.

    Args:
        path: Absolute path to directory

    Raises:
        OSError if directory creation fails (excluding already exists)
    """
    if not os.path.exists(path):
        os.makedirs(path)

def get_video_extensions():
    """
    Returns set of supported video file extensions (case-insensitive).

    Returns:
        set: Video extensions including '.mp4', '.webm', '.avi', '.mov'
    """
    return {'.mp4', '.webm', '.avi', '.mov'}

def is_video_file(filename):
    """
    Checks if a file is a supported video format.

    Args:
        filename: Name of file to check

    Returns:
        bool: True if file has video extension (case-insensitive)
    """
    _, ext = os.path.splitext(filename)
    return ext.lower() in get_video_extensions()

def move_file_to_archive(file_path, archive_subdir_name='_old'):
    """
    Moves a file to an archive subdirectory in the same parent directory.

    Args:
        file_path: Absolute path to file to move
        archive_subdir_name: Name of archive subdirectory (default: '_old')

    Returns:
        str: New path where file was moved, or None if failed

    Side effects:
        - Creates archive subdirectory if needed
        - Moves file to archive
        - Handles filename conflicts by appending timestamp
    """
    try:
        parent_dir = os.path.dirname(file_path)
        filename = os.path.basename(file_path)
        archive_dir = os.path.join(parent_dir, archive_subdir_name)

        ensure_directory_exists(archive_dir)

        # Handle filename conflicts by appending timestamp
        dest_path = os.path.join(archive_dir, filename)
        if os.path.exists(dest_path):
            base_name, ext = os.path.splitext(filename)
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"{base_name}_{timestamp}{ext}"
            dest_path = os.path.join(archive_dir, filename)

        shutil.move(file_path, dest_path)
        return dest_path
    except Exception as e:
        print(f"Error moving file {file_path}: {e}")
        return None

def move_existing_audio_files(input_dir):
    """
    Moves existing WAV files from input directory to _old subdirectory.

    Args:
        input_dir: Absolute path to input directory

    Returns:
        int: Number of files moved

    Side effects:
        - Creates _old subdirectory if needed
        - Moves .wav files to _old subdirectory
        - Prints status messages
    """
    moved_count = 0

    try:
        # Find all WAV files (exclude hidden files)
        wav_files = [
            f for f in os.listdir(input_dir)
            if os.path.isfile(os.path.join(input_dir, f))
            and f.lower().endswith('.wav')
            and not f.startswith('.')
        ]

        for wav_file in wav_files:
            file_path = os.path.join(input_dir, wav_file)
            if move_file_to_archive(file_path):
                moved_count += 1

    except Exception as e:
        print(f"Error moving audio files: {e}")

    return moved_count

def extract_audio_from_video(video_path, output_path):
    """
    Extracts audio from video file using ffmpeg with standardized settings.

    Args:
        video_path: Absolute path to input video file
        output_path: Absolute path for output WAV file

    Returns:
        bool: True if extraction succeeded, False otherwise

    Side effects:
        - Creates WAV file at output_path
        - Prints progress/error messages to console
    """
    import subprocess

    cmd = [
        'ffmpeg', '-y', '-i', video_path,
        '-ac', '1',      # mono audio
        '-ar', '16000',  # 16kHz sample rate
        '-vn',           # no video
        output_path
    ]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True,
            timeout=600  # 10 minute timeout for large files
        )
        return True

    except subprocess.TimeoutExpired:
        print(f"    Error: Extraction timed out after 10 minutes")
        return False

    except subprocess.CalledProcessError as e:
        print(f"    Error: ffmpeg failed with code {e.returncode}")
        if e.stderr:
            # Parse common ffmpeg errors
            if "Invalid data found" in e.stderr:
                print(f"    Reason: Invalid or corrupted video file")
            elif "Permission denied" in e.stderr:
                print(f"    Reason: Permission denied")
            elif "No such file or directory" in e.stderr:
                print(f"    Reason: File not found")
            else:
                # Get the last non-empty line from stderr
                stderr_lines = [line.strip() for line in e.stderr.split('\n') if line.strip()]
                if stderr_lines:
                    print(f"    Reason: {stderr_lines[-1]}")
        return False

    except FileNotFoundError:
        print(f"    Error: ffmpeg not found - please install ffmpeg")
        raise  # This is a critical error, should stop execution

def split_audio_if_needed(input_path, max_bytes=25*1024*1024):
    """
    If input_path is larger than max_bytes, split it into <max_bytes chunks using ffmpeg.
    Returns a list of paths to files that are all under the size limit.
    """
    import subprocess
    import math
    
    if os.path.getsize(input_path) <= max_bytes:
        return [input_path]

    print(f"[!] File '{os.path.basename(input_path)}' is too large (>25MB). Splitting into smaller chunks...")
    # Get duration of the audio file
    try:
        import wave
        with wave.open(input_path, 'rb') as wav:
            frames = wav.getnframes()
            rate = wav.getframerate()
            duration = frames / float(rate)
    except Exception:
        # fallback to ffprobe
        result = subprocess.run([
            'ffprobe', '-v', 'error', '-show_entries', 'format=duration',
            '-of', 'default=noprint_wrappers=1:nokey=1', input_path
        ], capture_output=True, text=True)
        duration = float(result.stdout.strip())

    # Estimate segment length
    filesize = os.path.getsize(input_path)
    n_segments = math.ceil(filesize / max_bytes)
    segment_length = duration / n_segments
    base, ext = os.path.splitext(input_path)
    output_files = []
    for i in range(n_segments):
        start = i * segment_length
        end = min(duration, (i+1) * segment_length)
        out_path = f"{base}_part{i+1}{ext}"
        cmd = [
            'ffmpeg', '-y', '-i', input_path,
            '-ss', str(int(start)), '-to', str(int(end)),
            '-c', 'copy', out_path
        ]
        subprocess.run(cmd, check=True)
        if os.path.getsize(out_path) <= max_bytes:
            output_files.append(out_path)
        else:
            print(f"[!] Warning: Split file {out_path} is still too large.")
    return output_files


def format_transcript_with_speakers(segments):
    """
    Formats a list of transcript segments with timestamps and speaker labels.
    Groups consecutive segments by speaker for better readability.

    Args:
        segments: List of dicts with keys: 'speaker', 'start', 'end', 'text'

    Returns:
        Formatted string with speaker blocks separated by blank lines
    """
    if not segments:
        return ""

    blocks = []
    current_speaker = None
    current_block_lines = []
    current_start_time = None

    for segment in segments:
        speaker = segment.get('speaker', 'Unknown')
        text = segment.get('text', '').strip()
        start = segment.get('start', 0)

        # Skip empty text segments
        if not text:
            continue

        # If speaker changed, save current block and start new one
        if speaker != current_speaker:
            if current_block_lines:
                # Format and save completed block
                hours = int(current_start_time // 3600)
                minutes = int((current_start_time % 3600) // 60)
                seconds = int(current_start_time % 60)
                timestamp = f"[{hours:02d}:{minutes:02d}:{seconds:02d}]"

                block = f"{timestamp} Speaker {current_speaker}:\n" + "\n".join(current_block_lines)
                blocks.append(block)

            # Start new block
            current_speaker = speaker
            current_start_time = start
            current_block_lines = [text]
        else:
            # Same speaker, add to current block
            current_block_lines.append(text)

    # Don't forget the last block
    if current_block_lines:
        hours = int(current_start_time // 3600)
        minutes = int((current_start_time % 3600) // 60)
        seconds = int(current_start_time % 60)
        timestamp = f"[{hours:02d}:{minutes:02d}:{seconds:02d}]"

        block = f"{timestamp} Speaker {current_speaker}:\n" + "\n".join(current_block_lines)
        blocks.append(block)

    return "\n\n".join(blocks)


def main():
    config = load_config()

    # Check that environment variables are set
    for k, v in config.items():
        if not v:
            print(f"\u001b[30;1mENVIRONMENT VARIABLE: \u001b[32;1m{k}\u001b[0m is not set!")
            exit(1)

    # Test mode: Set to True to stop after extraction (no transcription)
    TEST_MODE = os.getenv("TEST_MODE", "false").lower() == "true"
    if TEST_MODE:
        print("*** TEST MODE ENABLED - Will stop after extraction ***\n")

    # ===================================================================
    # PHASE 1: Archive existing WAV files
    # ===================================================================
    print("Phase 1: Moving existing audio files to archive...")
    moved_count = move_existing_audio_files(config["asset_input_dir"])
    print(f"Moved {moved_count} existing audio files to _old\n")

    # ===================================================================
    # PHASE 2: Extract audio from videos
    # ===================================================================
    print("Phase 2: Extracting audio from video files...")

    # Check if video input directory exists
    if not os.path.exists(config["video_input_dir"]):
        ensure_directory_exists(config["video_input_dir"])

    video_files = [
        f for f in os.listdir(config["video_input_dir"])
        if os.path.isfile(os.path.join(config["video_input_dir"], f))
        and is_video_file(f)
        and not f.startswith('.')
    ]

    extracted_videos = {}  # Maps video_filename -> wav_filename

    for video_filename in video_files:
        video_path = os.path.join(config["video_input_dir"], video_filename)
        base_name = os.path.splitext(video_filename)[0]
        wav_filename = f"{base_name}.wav"
        wav_path = os.path.join(config["asset_input_dir"], wav_filename)

        print(f"Extracting: {video_filename} -> {wav_filename}")
        if extract_audio_from_video(video_path, wav_path):
            extracted_videos[video_filename] = wav_filename
            print(f"  ✓ Success")
        else:
            print(f"  ✗ Failed")

    print(f"Extracted audio from {len(extracted_videos)} video files\n")

    # Exit early in test mode (no transcription)
    if TEST_MODE:
        print("*** TEST MODE: Stopping here (no transcription) ***")
        return

    # ===================================================================
    # PHASE 3: Transcribe audio files
    # ===================================================================
    client = OpenAI(api_key=config["openai_api_key"])

    audio_files = [
        f for f in os.listdir(config["asset_input_dir"])
        if os.path.isfile(os.path.join(config["asset_input_dir"], f))
        and f.lower().endswith('.wav')
        and not f.startswith('.')
    ]
    print(f"Phase 3: Transcribing {len(audio_files)} audio files\n")

    successfully_transcribed = set()

    for idx, input_filename in enumerate(audio_files, 1):
        full_input_path = os.path.join(config["asset_input_dir"], input_filename)

        # Check file size and split if needed
        max_bytes = 25 * 1024 * 1024  # 25MB
        files_to_process = split_audio_if_needed(full_input_path, max_bytes=max_bytes)

        print("Transcribing:")
        print("===================================")

        # Collect all segments from all parts
        all_segments = []
        cumulative_duration = 0

        try:
            for part_idx, part_path in enumerate(files_to_process, 1):
                print(f"{os.path.basename(part_path)} - ", end="", flush=True)
                try:
                    with open(part_path, "rb") as audio_file:
                        print("Transcribing ... ", end="", flush=True)

                        # Call OpenAI API with diarization model
                        response = client.audio.transcriptions.create(
                            file=audio_file,
                            model="gpt-4o-transcribe-diarize",
                            response_format="diarized_json",
                            chunking_strategy="auto"
                        )

                        print("Done!")

                        # Extract segments from TranscriptionDiarized response
                        segments = []
                        if hasattr(response, 'segments'):
                            for seg in response.segments:
                                # Convert Pydantic model to dict
                                if hasattr(seg, 'model_dump'):
                                    segments.append(seg.model_dump())
                                elif hasattr(seg, '__dict__'):
                                    segments.append(seg.__dict__)
                                elif isinstance(seg, dict):
                                    segments.append(seg)

                        print(f" ({len(segments)} segments)", end="")

                        # Adjust timestamps for parts after the first
                        if part_idx > 1 and segments:
                            for segment in segments:
                                segment['start'] += cumulative_duration
                                if 'end' in segment:
                                    segment['end'] += cumulative_duration

                        all_segments.extend(segments)

                        # Get duration of this part for next iteration's offset
                        if part_idx < len(files_to_process):
                            import subprocess
                            try:
                                # Try to get duration using wave module first
                                import wave
                                with wave.open(part_path, 'rb') as wav:
                                    frames = wav.getnframes()
                                    rate = wav.getframerate()
                                    duration = frames / float(rate)
                            except Exception:
                                # Fallback to ffprobe
                                result = subprocess.run([
                                    'ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                                    '-of', 'default=noprint_wrappers=1:nokey=1', part_path
                                ], capture_output=True, text=True)
                                duration = float(result.stdout.strip())

                            cumulative_duration += duration

                except Exception as e:
                    print(f"Failed! ({e})")
                    continue

            # Write combined transcript to single output file
            if all_segments:
                base_name, _ = os.path.splitext(input_filename)
                output_filename = f"OUTPUT-{base_name}.txt"
                full_output_path = os.path.join(config["asset_output_dir"], output_filename)

                formatted_transcript = format_transcript_with_speakers(all_segments)
                with open(full_output_path, 'w') as f:
                    f.write(formatted_transcript)

                successfully_transcribed.add(input_filename)
                print(f"\nWrote combined transcript to: {output_filename}")
            else:
                print("\nNo segments to write.")

        except Exception as e:
            print(f"\nTranscription failed for {input_filename}: {e}")
            continue

        print("===================================\n")

    # ===================================================================
    # PHASE 4: Archive processed videos
    # ===================================================================
    print("\nPhase 4: Archiving processed video files...")
    archived_count = 0

    for video_filename, wav_filename in extracted_videos.items():
        if wav_filename in successfully_transcribed:
            video_path = os.path.join(config["video_input_dir"], video_filename)
            video_archive_dir = os.path.join(config["video_input_dir"], "_old")

            ensure_directory_exists(video_archive_dir)
            archive_path = os.path.join(video_archive_dir, video_filename)

            try:
                shutil.move(video_path, archive_path)
                archived_count += 1
                print(f"  ✓ Archived: {video_filename} -> video/_old/")
            except Exception as e:
                print(f"  ✗ Failed to archive {video_filename}: {e}")
        else:
            print(f"  ⊘ Skipping {video_filename} (transcription failed)")

    print(f"Archived {archived_count} video files")
    print("===================================\n")



if __name__ == "__main__":
    main()