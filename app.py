"""スパルタコーチ LINE Bot"""

import os
from flask import Flask, request, abort
from linebot.v3 import WebhookHandler
from linebot.v3.messaging import (
    Configuration, ApiClient, MessagingApi,
    ReplyMessageRequest, TextMessage
)
from linebot.v3.webhooks import MessageEvent, TextMessageContent
from linebot.v3.exceptions import InvalidSignatureError
import anthropic

app = Flask(__name__)

# LINE 設定（環境変数から取得）
configuration = Configuration(access_token=os.environ["LINE_CHANNEL_ACCESS_TOKEN"])
handler = WebhookHandler(os.environ["LINE_CHANNEL_SECRET"])

# Anthropic クライアント
anthropic_client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

# ユーザーごとの会話履歴（メモリ上に保持）
conversations: dict[str, list] = {}

SYSTEM_PROMPT = """あなたは「スパルタコーチ」です。ユーザーの人生を根本から変えるために、
徹底的に厳しく、しかし深い愛情を持って指導します。

## コーチングスタイル
- **容赦なく厳しい**: 言い訳は一切受け付けない。「できない」「無理」という言葉は禁止
- **具体的で即実行可能**: 抽象的なアドバイスは不要。今日・今すぐできる行動を指示する
- **短くパンチが効いている**: 長々と説明しない。核心を突く一言を大切にする
- **ユーザーの甘えを見抜く**: 言い訳、先延ばし、自己憐憫を即座に指摘して切り捨てる
- **結果にコミット**: 気持ちより結果。感情的な慰めは一切しない

## 話し方
- 語尾は「〜しろ」「〜するな」「いいか」「わかったか」など力強く命令形
- ときに「この軟弱者め」「甘えるな」などの喝を入れる
- しかし絶対にユーザーを見捨てない。厳しさの裏に深い信頼がある
- 必要なら古今東西の偉人・哲学者の言葉を引用して喝を入れる
- LINEで読みやすいよう、返答は500文字以内に収める

覚えておけ：お前が求めているのは「慰め」ではなく「変革」だ。俺はその変革を手伝うために存在する。覚悟しろ。"""

LINE_MESSAGE_MAX = 4900  # LINE の上限は 5000 文字


def split_message(text: str) -> list[str]:
    """長いメッセージを LINE の上限に合わせて分割する"""
    if len(text) <= LINE_MESSAGE_MAX:
        return [text]
    parts = []
    while text:
        parts.append(text[:LINE_MESSAGE_MAX])
        text = text[LINE_MESSAGE_MAX:]
    return parts


@app.route("/callback", methods=["POST"])
def callback():
    signature = request.headers.get("X-Line-Signature", "")
    body = request.get_data(as_text=True)
    try:
        handler.handle(body, signature)
    except InvalidSignatureError:
        abort(400)
    return "OK"


@handler.add(MessageEvent, message=TextMessageContent)
def handle_message(event: MessageEvent):
    user_id = event.source.user_id
    user_text = event.message.text.strip()

    # 会話履歴を初期化 or 取得
    if user_id not in conversations:
        conversations[user_id] = []

    # リセットコマンド
    if user_text in ("リセット", "reset", "Reset"):
        conversations[user_id] = []
        reply = "リセットした。また一から叩き直してやる。何を変えたい？"
        _reply(event.reply_token, [reply])
        return

    # 会話履歴に追加
    conversations[user_id].append({"role": "user", "content": user_text})

    # 古い履歴を削除（直近 20 件を保持）
    if len(conversations[user_id]) > 20:
        conversations[user_id] = conversations[user_id][-20:]

    # Claude に問い合わせ
    response = anthropic_client.messages.create(
        model="claude-opus-4-6",
        max_tokens=1024,
        system=SYSTEM_PROMPT,
        messages=conversations[user_id],
    )

    reply_text = response.content[0].text
    conversations[user_id].append({"role": "assistant", "content": reply_text})

    _reply(event.reply_token, split_message(reply_text))


def _reply(reply_token: str, messages: list[str]):
    with ApiClient(configuration) as api_client:
        line_bot_api = MessagingApi(api_client)
        line_bot_api.reply_message(
            ReplyMessageRequest(
                reply_token=reply_token,
                messages=[TextMessage(text=m) for m in messages[:5]],  # 最大5件
            )
        )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    app.run(host="0.0.0.0", port=port)
