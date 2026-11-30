"""Slack review thread: one thread per dish in SOCIAL_SLACK_CHANNEL (vartobot).

The owner replies in the thread: an approval word approves the latest version,
anything else is feedback for the next version."""
import re

APPROVE = {'ok', 'okay', 'ano', 'jo', 'beru', 'schvaluji', 'schváleno', 'schvaleno', 'super', 'approve',
           'approved', 'yes', '✅', '👍', ':white_check_mark:', ':+1:', ':thumbsup:', ':heavy_check_mark:'}


def _is_approval(text: str) -> bool:
    t = re.sub(r'[.!]+$', '', text.strip().lower()).strip()
    return t in APPROVE


def read_verdict(messages, since_ts: str, bot_user_id: str):
    """-> ('approve', '') | ('feedback', text) | (None, '') for replies newer than since_ts."""
    new = [
        m for m in messages
        if float(m.get('ts', 0)) > float(since_ts or 0)
        and not m.get('bot_id') and m.get('user') and m.get('user') != bot_user_id
        and (m.get('text') or '').strip()
    ]
    if not new:
        return None, ''
    if any(_is_approval(m['text']) for m in new):
        return 'approve', ''
    return 'feedback', '\n'.join(m['text'].strip() for m in new)


class SlackReview:
    def __init__(self, client, channel: str):
        self.client = client
        self.channel = channel
        self._bot_user_id = None

    @property
    def bot_user_id(self) -> str:
        if self._bot_user_id is None:
            self._bot_user_id = self.client.auth_test()['user_id']
        return self._bot_user_id

    def open_thread(self, text: str) -> str:
        return self.client.chat_postMessage(channel=self.channel, text=text)['ts']

    def post_version(self, thread_ts: str, path, title: str) -> str:
        """Upload the image into the thread, then a prompt line whose ts marks
        'replies after this are about this version'."""
        self.client.files_upload_v2(channel=self.channel, thread_ts=thread_ts,
                                    file=str(path), title=title)
        return self.client.chat_postMessage(
            channel=self.channel, thread_ts=thread_ts,
            text=f'↑ {title}. Odpověz *ok*, nebo napiš, co změnit (byt, talíř, světlo, jídlo).')['ts']

    def replies(self, thread_ts: str) -> list:
        return self.client.conversations_replies(channel=self.channel, ts=thread_ts, limit=200)['messages']

    def say(self, thread_ts: str, text: str) -> None:
        self.client.chat_postMessage(channel=self.channel, thread_ts=thread_ts, text=text)
