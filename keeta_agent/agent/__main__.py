# -*- coding: utf-8 -*-
"""تشغيل الوكيل:  python -m agent  [--port 8090] [--show-browser] [--open]

    --set-password   يضبط كلمة مرور الواجهة من سطر الأوامر ويخرج
"""
import argparse
import asyncio
import getpass
import logging
import os
import sys
import webbrowser
from pathlib import Path

from aiohttp import web

from .config import Config
from .core import Agent
from .web import AgentWeb


def default_data_dir():
    if os.name == 'nt':
        base = os.environ.get('LOCALAPPDATA') or str(Path.home())
        return Path(base) / 'KeetaAgent'
    return Path.home() / '.keeta_agent'


async def serve(args):
    config = Config(args.data_dir)
    agent = Agent(config, headless=not args.show_browser)
    await agent.start()
    runner = web.AppRunner(AgentWeb(agent).app(), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, args.host, args.port).start()
    url = 'http://%s:%d' % ('localhost' if args.host in ('127.0.0.1', '0.0.0.0')
                            else args.host, args.port)
    logging.info('Keeta agent interface: %s', url)
    print('\n  واجهة الوكيل: %s\n' % url, flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()
        await agent.stop()


def main():
    parser = argparse.ArgumentParser(prog='keeta-agent')
    parser.add_argument('--data-dir', type=Path, default=default_data_dir())
    # 127.0.0.1 وحده افتراضاً: الواجهة تتحكم بجلسة Keeta، فلا تُفتح للشبكة.
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8090)
    parser.add_argument('--show-browser', action='store_true',
                        help='open a visible browser window as well')
    parser.add_argument('--open', action='store_true',
                        help='open the interface in the default browser')
    parser.add_argument('--set-password', action='store_true')
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO,
                        format='%(asctime)s %(levelname)s %(message)s')
    if args.set_password:
        password = getpass.getpass('New interface password: ')
        if password != getpass.getpass('Repeat it: '):
            sys.exit('The passwords do not match.')
        Config(args.data_dir).set_password(password)
        print('Password saved.')
        return
    try:
        asyncio.run(serve(args))
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
