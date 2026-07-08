import requests
import csv
import time
import argparse
import json
import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from typing import Optional, Dict, List
from pathlib import Path

DEFAULT_HISTORY_FILE = "status_history.json"

def parse_args() -> argparse.Namespace:
    """Парсит аргументы командной строки."""
    parser = argparse.ArgumentParser(description="Проверка доступности веб-сайтов")
    
    # Источник URL: файл или аргументы
    url_group = parser.add_mutually_exclusive_group(required=True)
    url_group.add_argument("--urls", type=str, help="Путь к файлу со списком URL")
    url_group.add_argument("url_list", nargs="*", help="Список URL через пробел")

    # Параметры запроса
    parser.add_argument("--timeout", type=float, default=5, help="Таймаут в секундах")
    parser.add_argument("--log-file", type=str, default="availability_log.csv",
                        help="Имя CSV-файла для логов")
    parser.add_argument("--interval", type=int, default=0, help="Интервал в минутах (0 = однократно)")
    parser.add_argument("--track-changes", action="store_true", help="Отслеживать изменения статуса")
    parser.add_argument("--changes-log", type=str, default="status_changes.log")
    parser.add_argument("--notify", action="store_true", help="Выводить ALERT в консоль")
    
    # Параметры email-уведомлений
    parser.add_argument("--email-notify", action="store_true", help="Отправлять уведомления на email")
    parser.add_argument("--email-to", type=str, help="Email получателя")
    parser.add_argument("--email-from", type=str, help="Email отправителя")
    parser.add_argument("--smtp-server", type=str, default="smtp.gmail.com", help="SMTP сервер")
    parser.add_argument("--smtp-port", type=int, default=587, help="SMTP порт")
    parser.add_argument("--smtp-user", type=str, help="Логин SMTP")
    parser.add_argument("--smtp-password", type=str, help="Пароль SMTP")
    
    return parser.parse_args()


def load_urls_from_file(filepath: str) -> List[str]:
    """Загружает список URL из текстового файла."""
    urls = []
    with open(filepath, 'r', encoding='utf-8') as f:
        for line in f:
            stripped = line.strip()
            if stripped and not stripped.startswith('#'):
                if not stripped.startswith(('http://', 'https://')):
                    stripped = 'https://' + stripped
                urls.append(stripped)
    return urls


def send_email_notification(args, subject: str, body: str):
    """Отправляет email-уведомление о смене статуса."""
    if not all([args.email_to, args.email_from, args.smtp_user, args.smtp_password]):
        print("⚠ Не все параметры email настроены, уведомление не отправлено")
        return
    
    try:
        msg = MIMEMultipart()
        msg['From'] = args.email_from
        msg['To'] = args.email_to
        msg['Subject'] = subject
        
        msg.attach(MIMEText(body, 'plain', 'utf-8'))
        
        # Подключаемся к SMTP серверу
        server = smtplib.SMTP(args.smtp_server, args.smtp_port)
        server.starttls()  # Шифрование соединения
        server.login(args.smtp_user, args.smtp_password)
        server.send_message(msg)
        server.quit()
        
        print(f"✉ Email-уведомление отправлено на {args.email_to}")
        
    except Exception as e:
        print(f"✗ Ошибка отправки email: {e}")


def check_website(url: str, timeout: float) -> Dict:
    result = {
        'url': url,
        'status_code': None,
        'response_time_ms': None,
        'status': 'DOWN',
        'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'error': None
    }
    
    try:
        start_time = time.time()
        response = requests.head(url, timeout=timeout, allow_redirects=True)
        
        if response.status_code == 405:
            with requests.get(url, timeout=timeout, allow_redirects=True, stream=True) as response:
                elapsed_ms = (time.time() - start_time) * 1000
                result['status_code'] = response.status_code
                result['response_time_ms'] = round(elapsed_ms, 2)
                result['status'] = 'UP' if 200 <= response.status_code < 300 else 'DOWN'
        else:
            elapsed_ms = (time.time() - start_time) * 1000
            result['status_code'] = response.status_code
            result['response_time_ms'] = round(elapsed_ms, 2)
            result['status'] = 'UP' if 200 <= response.status_code < 300 else 'DOWN'
            
    except requests.exceptions.Timeout:
        result['error'] = f"Timeout ({timeout}s)"
        result['response_time_ms'] = round(timeout * 1000, 2)
        
    except requests.exceptions.ConnectionError:
        result['error'] = "Connection Error"
        
    except requests.exceptions.RequestException as e:
        result['error'] = f"Request Error: {type(e).__name__}"
        
    except Exception as e:
        result['error'] = f"Unexpected Error: {str(e)}"
    
    return result


def write_to_csv(filepath: str, data: Dict, write_header: bool = False):
    """Записывает результат проверки в CSV-файл."""
    file_exists = os.path.exists(filepath)
    file_empty = not file_exists or os.path.getsize(filepath) == 0
    
    with open(filepath, 'a', newline='', encoding='utf-8') as csvfile:
        writer = csv.writer(csvfile)
        
        if write_header or file_empty:
            writer.writerow(['URL', 'StatusCode', 'ResponseTimeMs', 'Status', 'Timestamp', 'Error'])
        
        writer.writerow([
            data['url'],
            data['status_code'] if data['status_code'] else '',
            data['response_time_ms'] if data['response_time_ms'] else '',
            data['status'],
            data['timestamp'],
            data['error'] if data['error'] else ''
        ])


def load_status_history(filepath: str) -> Dict[str, str]:
    """Загружает историю статусов из JSON-файла."""
    if os.path.exists(filepath):
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            return {}
    return {}


def save_status_history(filepath: str, history: Dict[str, str]):
    """Сохраняет историю статусов в JSON-файл."""
    try:
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(history, f, ensure_ascii=False, indent=2)
    except IOError as e:
        print(f"Ошибка сохранения истории: {e}")


def log_status_change(url: str, old_status: str, new_status: str, changes_log: str, 
                      notify: bool, args=None):
    """Логирует изменение статуса и отправляет уведомления."""
    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    message = f"[{timestamp}] ALERT: Status of {url} changed from {old_status} to {new_status}"
    
    # Запись в файл изменений
    with open(changes_log, 'a', encoding='utf-8') as f:
        f.write(message + '\n')
    
    # Уведомление в консоль
    if notify:
        print(f"\033[93m{message}\033[0m")
    
    # Email-уведомление
    if args and args.email_notify:
        subject = f"🚨 Alert: {url} is now {new_status}"
        body = (
            f"Status Change Alert\n"
            f"{'='*40}\n"
            f"URL: {url}\n"
            f"Previous Status: {old_status}\n"
            f"Current Status: {new_status}\n"
            f"Time: {timestamp}\n"
            f"{'='*40}\n"
            f"This is an automated message from the website availability monitor."
        )
        send_email_notification(args, subject, body)


def print_result(data: Dict):
    """Выводит результат проверки в консоль."""
    status_symbol = "✓" if data['status'] == 'UP' else "✗"
    status_color = "\033[92m" if data['status'] == 'UP' else "\033[91m"
    reset_color = "\033[0m"
    
    time_str = f"{data['response_time_ms']:.2f}ms" if data['response_time_ms'] else "N/A"
    code_str = str(data['status_code']) if data['status_code'] else "N/A"
    error_str = f" [{data['error']}]" if data['error'] else ""
    
    print(f"{status_color}{status_symbol}{reset_color} {data['url']} - "
          f"Status: {code_str}, Time: {time_str}, Result: {data['status']}{error_str}")


def main():
    args = parse_args()
    
    # Загружаем список URL
    if args.urls:
        try:
            urls = load_urls_from_file(args.urls)
        except FileNotFoundError:
            print(f"Файл '{args.urls}' не найден")
            return
    else:
        urls = args.url_list
        urls = [u if u.startswith(('http://', 'https://')) else 'https://' + u for u in urls]
    
    print(f"Запуск проверки {len(urls)} сайт(ов)...")
    
    # Подготовка CSV и истории
    csv_needs_header = not os.path.exists(args.log_file) or os.path.getsize(args.log_file) == 0
    status_history = load_status_history(DEFAULT_HISTORY_FILE) if args.track_changes else {}
    
    first_run = len(status_history) == 0 and args.track_changes
    
    try:
        while True:
            for url in urls:
                result = check_website(url, args.timeout)
                print_result(result)
                write_to_csv(args.log_file, result, csv_needs_header)
                csv_needs_header = False
                
                if args.track_changes:
                    old = status_history.get(url)
                    new = result['status']
                    
                    if first_run:
                        status_history[url] = new
                    elif old and old != new:
                        # Передаём args для возможности отправки email
                        log_status_change(url, old, new, args.changes_log, args.notify, args)
                        status_history[url] = new
                    elif not old:
                        status_history[url] = new
            
            if args.track_changes:
                save_status_history(DEFAULT_HISTORY_FILE, status_history)
                first_run = False
            
            if args.interval <= 0:
                break
                
            print(f"\nОжидание {args.interval} мин...\n")
            time.sleep(args.interval * 60)
            
    except KeyboardInterrupt:
        print("\nЗавершено пользователем (Ctrl+C)")
    finally:
        if args.track_changes:
            save_status_history(DEFAULT_HISTORY_FILE, status_history)
        print(f"\nРезультаты: {args.log_file}")


if __name__ == "__main__":
    main()