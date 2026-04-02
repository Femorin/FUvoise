# FUvoice - Программа для изменения голоса в реальном времени

Это приложение для модуляции голоса, написанное на Python с использованием PyQt6. Позволяет обрабатывать входящий звук с микрофона, применять эффекты (сдвиг высоты тона, эквалайзер) и направлять его в виртуальный кабель.

## Требования

- Windows (для работы виртуального кабеля VB-Audio)
- Python 3.10+
- Зависимости (см. `requirements.txt`)

## Установка и запуск

1. Склонируйте репозиторий.
2. Установите зависимости: `pip install -r requirements.txt`.
3. Установите драйвер VB-Audio Virtual Cable по ссылке: https://vb-audio.com/Cable/
4. Запустите приложение: `python main.py`.
5. В настройках программы выберите микрофон (Слева) и виртуальный кабель (Справа).
6. Нажмите "Применить настройки и запустить звук" (Внизу).
7. В других программах выберите микрофон "CABLE (VB-Audio Virtual Cable)".

## Горячие клавиши

- По умолчанию горячие клавиши - F10 (Голос демона), F12 (Голос гоблина), F9 (Нормальный, ресет.)

> **Примечание:** Для вывода звука в другие программы потребуется установить **VB-Audio Virtual Cable**.

- Это вы сможете сделать по ссылке: https://vb-audio.com/Cable/
- После установки запустите программу.

----------------------------------------------------------------------------------------------------------------------------------------

# FUvoice - A programme for real-time voice modification
This is a voice modulation application written in Python using PyQt6. It allows you to process incoming audio from a microphone, apply effects (pitch shifting, equaliser) and route it to a virtual cable.

## Requirements
- Windows (for the VB-Audio virtual cable to work)
- Python 3.10+
- Dependencies (see `requirements.txt`)

## Installation and launch
1. Clone the repository.
2. Install dependencies: `pip install -r requirements.txt`.
3. Install the VB-Audio Virtual Cable driver from the link: https://vb-audio.com/Cable/
4. Run the application: `python main.py`.
5. In the programme settings, select the microphone (Left) and the virtual cable (Right).
6. Click ‘Apply settings and play sound’ (at the bottom).
7. In other programmes, select the ‘CABLE (VB-Audio Virtual Cable)’ microphone.

## Hotkeys
- Default hotkeys: F10 (Demon voice), F12 (Goblin voice), F9 (Normal, reset).

> **Note:** To output audio to other programmes, you will need to install **VB-Audio Virtual Cable**.
- You can do this via the link: https://vb-audio.com/Cable/
- After installation, launch the programme.
