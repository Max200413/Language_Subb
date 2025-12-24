import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext,simpledialog,ttk
import os
import vlc
from moviepy.video.io.VideoFileClip import VideoFileClip
import whisper
import ffmpeg
import subprocess
from deep_translator import GoogleTranslator
import re

import threading

def start_processing(filepath, text_box, entry_file):
    thread = threading.Thread(target=extract_audio_and_subtitles,args=(filepath, text_box))
    thread.start()

# Путь к VLC для воспроизведения
vlc_path = r"D:\PyCharm\VLC"
os.add_dll_directory(vlc_path)

# Загружаем модель один раз
model = whisper.load_model("medium", device="cpu")

# === Функции ===
def update_progress(value):
    progress["value"] = value
    progress_label.config(text=f"Прогресс: {value}%")
    root.update_idletasks()

def run_ffmpeg_with_progress(video_path, srt_file, output_path, duration):
    command = [
        "ffmpeg",
        "-i", video_path,
        "-vf", f"subtitles={srt_file}",
        "-c:a", "copy",
        "-y",
        "-progress", "pipe:1",
        "-nostats",
        output_path
    ]

    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)

    for line in process.stdout:
        match = re.search(r"out_time_ms=(\d+)", line)
        if match:
            ms = int(match.group(1))
            percent = 80 + int((ms / (duration * 1_000_000)) * 20)  # 80–100%
            root.after(0, update_progress, min(percent, 99))

    process.wait()
    root.after(0, update_progress, 100)

def choose_language_src():
    global chosen_lang_src
    lang = simpledialog.askstring("Язык видео", "Введите язык озвучки (например: en, de, fr, es, zh):")
    if lang:
        chosen_lang_src = lang
        messagebox.showinfo("Выбран язык", f"Видео озвучено на: {chosen_lang_src}")
        #print("ПИДОР")

def choose_language_dst():
    global chosen_lang_dst
    lang = simpledialog.askstring("Язык перевода", "Введите язык перевода (например: ru, en, de, fr, es, zh):")
    if lang:
        chosen_lang_dst = lang
        messagebox.showinfo("Выбран перевод", f"Субтитры будут на: {chosen_lang_dst}")


def recog_speech_translate(audio_path, words_per_sub=6):
    print(f"Whisper: распознаём аудио на {chosen_lang_src} и переводим на {chosen_lang_dst}...")

    result = model.transcribe(audio_path, language=chosen_lang_src, verbose=False)

    total_segments = len(result["segments"])
    segments_list = []

    for i, seg in enumerate(result["segments"], start=1):
        translated_text = GoogleTranslator(source="auto", target=chosen_lang_dst).translate(seg["text"].strip())

        segment_data = {
            "start": seg["start"],
            "end": seg["end"],
            "text": translated_text
        }

        # ✅ теперь words_per_sub передаётся как параметр
        small_subs = split_segment_into_small_subs(segment_data, words_per_sub=words_per_sub)
        segments_list.extend(small_subs)

        percent = int((i / total_segments) * 80)
        root.after(0, update_progress, percent)

    return segments_list



def choose_video():
    filepath = filedialog.askopenfilename(
        title="Выберите видеофайл",
        filetypes=[("Video files", "*.mp4 *.avi *.mkv *.mov")]
    )
    if filepath:
        messagebox.showinfo("Файл выбран", f"Вы выбрали:\n{filepath}")
        print(f"Файл выбран {filepath}")
        entry_file.delete(0, tk.END)
        entry_file.insert(0, filepath)
        play_video(filepath)
        process_video(filepath)
        start_processing(filepath, text_box, entry_file)


def play_video(filepath):
    player = vlc.MediaPlayer(filepath)
    player.play()

def extract_audio_and_subtitles(video_path, text_box):
    try:
        output_audio = "audio.wav"
        output_video = r"D:\PyCharm\Itog_Video\subtitled_full.mp4"

        clip = VideoFileClip(video_path)
        duration = clip.duration

        if duration <= 480:
            clip.audio.write_audiofile(output_audio)
            root.after(0, update_progress, 10)
        else:
            ffmpeg.input(video_path).output(output_audio).run(overwrite_output=True)

        clip.close()
        print(f"Аудио сохранено в {output_audio}")

        srt_file = create_translated_srt(output_audio, "temp_subtitles.srt")
        os.makedirs(os.path.dirname(output_video), exist_ok=True)

        text_box.delete(1.0, tk.END)
        with open(srt_file, "r", encoding="utf-8") as f:
            text_box.insert(tk.END, f.read())

        #command = f'ffmpeg -i "{video_path}" -vf subtitles="{ass_file}:force_style=\'Fontsize=24,PrimaryColour=&HFFFFFF&\'" -c:a copy "{output_video}"'
        #subprocess.run(command, shell=True, check=True)
        run_ffmpeg_with_progress(video_path, srt_file, output_video, duration)

        print("Видео с субтитрами готово:", output_video)

    except Exception as e:
        print("Ошибка:", e)

def normalize_audio_ffmpeg(input_path, output_path="normalized_audio.wav"):
    """
    Нормализует громкость аудио через ffmpeg и сохраняет в output_path.
    """
    command = [
        "ffmpeg",
        "-i", input_path,
        "-af", "loudnorm",
        "-y",
        output_path
    ]
    subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return output_path

def split_segment_into_small_subs(segment, words_per_sub=3):
    """
    Разбивает сегмент на мини-субтитры по words_per_sub слов
    с более точными таймкодами.
    segment = {"start": float, "end": float, "text": str}
    """
    words = segment["text"].split()
    small_subs = []
    if not words:
        return small_subs

    total_words = len(words)
    total_duration = segment["end"] - segment["start"]
    word_duration = total_duration / total_words  # длительность одного слова

    for i in range(0, total_words, words_per_sub):
        chunk_words = words[i:i + words_per_sub]
        start_time = segment["start"] + i * word_duration
        end_time = start_time + len(chunk_words) * word_duration

        small_subs.append({
            "start": start_time,
            "end": end_time,
            "text": " ".join(chunk_words)
        })

    return small_subs



def format_time_srt(seconds: float) -> str:
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((seconds % 1) * 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def create_translated_srt(audio_path, output_srt_path):
    segments_list = recog_speech_translate(audio_path)  # тут уже и язык, и перевод

    with open(output_srt_path, 'w', encoding='utf-8') as srt_file:
        for i, seg in enumerate(segments_list, start=1):
            start = format_time_srt(seg["start"])
            end = format_time_srt(seg["end"])
            text = seg["text"].replace("\n", " ").strip()
            srt_file.write(f"{i}\n{start} --> {end}\n{text}\n\n")

    return output_srt_path


def add_ass_to_video(video_path, ass_path, output_path="subtitled_video.mp4"):
    """
    Накладывает ASS субтитры на видео через ffmpeg с фиксированным положением внизу.
    """
    if not os.path.exists(os.path.dirname(output_path)):
        os.makedirs(os.path.dirname(output_path), exist_ok=True)

    command = [
        "ffmpeg",
        "-i", video_path,
        "-vf", f"ass={ass_path}",
        "-c:a", "copy",
        "-y",
        output_path
    ]
    subprocess.run(command, check=True)
    print(f"Видео с субтитрами сохранено: {output_path}")
    return output_path



def process_video(filepath):
    print(f"Обработка видео: {filepath}")


# === GUI ===
root = tk.Tk()
root.title("Видео -> Субтитры")
root.geometry("800x600")

entry_file = tk.Entry(root, width=80)
entry_file.pack(pady=10, padx=10)

btn_choose = tk.Button(root, text="Выбрать файл", command=choose_video)
btn_choose.pack(pady=10)


btn_lang = tk.Button(root, text="Выбрать язык озвучки", command=choose_language_src)
btn_lang.pack(pady=10)
Text_btn_lang = tk.Label(root,text = choose_language_src)

btn_lang_dst = tk.Button(root,text = "Язык субтитров",command = choose_language_dst)
btn_lang_dst.pack(pady=10)
Text_btn_lang_dst = tk.Label(root,text = choose_language_dst)

progress = ttk.Progressbar(root, orient="horizontal", length=400, mode="determinate")
progress.pack(pady=10)

progress_label = tk.Label(root, text="Прогресс: 0%")
progress_label.pack(pady=5)

text_box = scrolledtext.ScrolledText(root, wrap=tk.WORD, width=90, height=25)
text_box.pack(pady=10, padx=10)

root.mainloop()