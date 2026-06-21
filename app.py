import requests
import csv
import time
import argparse
import json
import os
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
    parser.add_argument("--log-file", type=str, default="results.csv")
    parser.add_argument("--interval", type=int, default=0, help="Интервал (0 = однократно)")
    parser.add_argument("--track-changes", action="store_true", help="Отслеживать изменения статуса")
    parser.add_argument("--changes-log", type=str, default="status_changes.log")
    parser.add_argument("--notify", action="store_true", help="Выводить ALERT в консоль")
    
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
        # Пробуем HEAD (быстрее, меньше трафика), при ошибке 405 fallback на GET
        start_time = time.time()
        response = requests.head(url, timeout=timeout, allow_redirects=True)
        
        # Если сервер не поддерживает HEAD, пробуем GET
        if response.status_code == 405:  # Method Not Allowed
            response = requests.get(url, timeout=timeout, allow_redirects=True, stream=True)
            response.close()  # Закрываем соединение сразу
            
        elapsed_ms = (time.time() - start_time) * 1000
        
        result['status_code'] = response.status_code
        result['response_time_ms'] = round(elapsed_ms, 2)
        
        # Статус UP для 2xx кодов
        if 200 <= response.status_code < 300:
            result['status'] = 'UP'
        else:
            result['status'] = 'DOWN'
            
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
    
    with open(filepath, 'a', newline='', encoding='utf-8') as csvfile:
        writer = csv.writer(csvfile)
        
        # Пишем заголовок, если файл новый или явно указано
        if write_header or not file_exists:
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
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(history, f, ensure_ascii=False, indent=2)


def log_status_change(url: str, old_status: str, new_status: str, changes_log: str, notify: bool):
    """Логирует изменение статуса и отправляет уведомление."""
    timestamp = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    message = f"[{timestamp}] ALERT: Status of {url} changed from {old_status} to {new_status}"
    
    # Запись в файл изменений
    with open(changes_log, 'a', encoding='utf-8') as f:
        f.write(message + '\n')
    
    # Уведомление в консоль
    if notify:
        print(f"{message}")

def print_result(data: Dict):
    """Выводит результат проверки в консоль в читаемом формате."""
    status_symbol = "✓" if data['status'] == 'UP' else "✗"
    status_color = "\033[92m" if data['status'] == 'UP' else "\033[91m"  # зеленый / красный
    reset_color = "\033[0m"
    
    time_str = f"{data['response_time_ms']:.2f}ms" if data['response_time_ms'] else "N/A"
    code_str = str(data['status_code']) if data['status_code'] else "N/A"
    error_str = f" [{data['error']}]" if data['error'] else ""
    
    print(f"{status_color}{status_symbol}{reset_color} {data['url']} - "
          f"Status: {code_str}, Time: {time_str}, Result: {data['status']}{error_str}")


def main():
    args = parse_args()  # 1. Получаем настройки от пользователя
    
    # 2. Загружаем список URL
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
    
    # 3. Подготовка CSV и истории
    csv_needs_header = not os.path.exists(args.log_file)
    status_history = load_status_history(DEFAULT_HISTORY_FILE) if args.track_changes else {}
    
    try:
        while True:  # Цикл периодической проверки
            for url in urls:  # Перебор всех сайтов
                result = check_website(url, args.timeout)  # Проверка
                print_result(result)                        # Вывод в консоль
                write_to_csv(args.log_file, result, csv_needs_header)  # Запись в CSV
                csv_needs_header = False
                
                # Отслеживание изменений
                if args.track_changes and result['status_code']:
                    old = status_history.get(url)
                    new = result['status']
                    if old and old != new:
                        log_status_change(url, old, new, args.changes_log, args.notify)
                    status_history[url] = new
            
            # Сохраняем историю после каждого цикла
            if args.track_changes:
                save_status_history(DEFAULT_HISTORY_FILE, status_history)
            
            # Если интервал = 0, выходим
            if args.interval <= 0:
                break
                
            # Ждём перед следующим циклом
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

# python app.py --urls test_urls.txt --timeout 3