package selfsts.bridge;

import com.badlogic.gdx.Gdx;
import com.badlogic.gdx.Input;
import com.badlogic.gdx.graphics.Color;
import com.badlogic.gdx.graphics.g2d.BitmapFont;
import com.badlogic.gdx.graphics.g2d.SpriteBatch;
import com.megacrit.cardcrawl.core.Settings;
import com.megacrit.cardcrawl.helpers.FontHelper;
import com.megacrit.cardcrawl.helpers.ImageMaster;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.concurrent.TimeUnit;

/** Only a confirmed button click or F5 sends a question. */
final class CoachPanel {
    private static final int QUESTION_LIMIT = 800;
    private static final int RESPONSE_LIMIT = 8000;
    private static final Color PANEL = new Color(0.047f, 0.094f, 0.108f, 0.97f);
    private static final Color EDGE = new Color(0.17f, 0.41f, 0.40f, 1f);
    private static final Color ACCENT = new Color(0.59f, 0.92f, 0.80f, 1f);
    private static final Color BODY = new Color(0.93f, 0.97f, 0.96f, 1f);
    private static final Color MUTED = new Color(0.70f, 0.78f, 0.77f, 1f);
    private static final Color GOLD = new Color(1f, 0.84f, 0.56f, 1f);
    private static final String FIRST = "为什么推荐这一步？比较一个可行的备选，说明证据和局限。";
    private static final String FOLLOW = "还有什么条件会让推荐改变？请验证一个可能的反例。";

    private static volatile boolean open;
    private static long node;
    private static long sequence;
    private static long pending;
    private static long deadline;
    private static String context = "";
    private static String draft = "";
    private static String notice = "";
    private static String pendingQuestion = "";
    private static final List<Message> messages = new ArrayList<>();
    private static final List<Row> rows = new ArrayList<>();
    private static final List<Row> preview = new ArrayList<>();
    private static boolean layoutDirty = true;
    private static boolean nativeReady, nativeFailed;
    private static final List<Row> editorLines = new ArrayList<>();
    private static String editorValue="";
    private static int editorCaret=-1, editorRow;
    private static float editorWidth;
    private static BitmapFont editorFont;
    private static final Color INPUT = new Color(0.095f,0.168f,0.185f,1f);
    private static final Color SEND = new Color(0.12f,0.48f,0.40f,1f);
    private static BitmapFont lastFont;
    private static float lastWidth;
    private static final Page conversationPage = new Page();
    private static final Page draftPage = new Page();
    private static int latestAnswer;

    private CoachPanel() {}

    private static final class Message {
        final String question;
        final String answer;

        Message(String question, String answer) {
            this.question = question;
            this.answer = answer;
        }
    }

    private static final class Row {
        final String value;
        final Color color;

        Row(String value, Color color) {
            this.value = value;
            this.color = color;
        }
    }

    static final class Page {
        private int first;
        private int last;
        private int capacity;
        private boolean follow = true;

        void reset() {
            first = 0;
            capacity = 0;
            follow = true;
        }

        int layout(int size, int available, int anchor) {
            capacity = available;
            if (available == 0) return 0;
            last = Math.max(0, size - available);
            first = Math.min(follow ? anchor : first, last);
            return first;
        }

        void turn(int direction) {
            if (capacity == 0) return;
            int next = Math.max(0, Math.min(last, first + direction * capacity));
            if (first != next) {
                first = next;
                follow = false;
            }
        }
    }

    /** Called by the worker stdout reader. Message IDs are local to this game process. */
    static synchronized void receive(String line) {
        if (line == null || line.length() > 44000) return;
        String[] fields = line.split(" ", 4);
        if (fields.length != 4 || !"@coach".equals(fields[0])) return;
        try {
            long at = Long.parseLong(fields[1]);
            long response = Long.parseLong(fields[2]);
            if (at < 0 || response < 0) return;
            String content = clean(new String(Base64.getDecoder().decode(fields[3]), StandardCharsets.UTF_8),
                    response == 0 ? 120 : RESPONSE_LIMIT);
            if (response == 0) {
                if (at != node) clear(at);
                context = content;
            } else if (at > 0 && at == node && response == pending) {
                if (messages.size() == 6) messages.remove(0);
                messages.add(new Message(pendingQuestion, content.isEmpty() ? "未收到可显示的回答。" : content));
                conversationPage.reset();
                layoutDirty = true;
                pending = 0;
                pendingQuestion = "";
                notice = "";
            }
        } catch (IllegalArgumentException ignored) {
            // A malformed coach reply cannot reach the game command path.
        }
    }

    private static String clean(String input, int limit) {
        if (input == null) return "";
        StringBuilder result = new StringBuilder();
        int count = 0;
        for (int i = 0; i < input.length() && count < limit;) {
            int cp = input.codePointAt(i);
            i += Character.charCount(cp);
            if (cp != '\n' && cp != '\r' && cp != '\t' &&
                    (Character.isISOControl(cp) || Character.getType(cp) == Character.FORMAT)) continue;
            if (cp == '\r') continue;
            result.appendCodePoint(cp == '\t' ? ' ' : cp);
            ++count;
        }
        return result.toString().trim();
    }

    static synchronized void reset() {
        open = false;
        detach();
        clear(0);
    }

    /** Used before HudOverlay's early exits, so a waiting panel can still be drawn. */
    static boolean visible() {
        return open && SteamSupport.show && SteamSupport.zh() && SteamSupport.hasGame();
    }

    private static void clear(long newNode) {
        node = newNode;
        pending = 0;
        pendingQuestion = "";
        context = "";
        draft = "";
        notice = "";
        messages.clear();
        conversationPage.reset();
        draftPage.reset();
        layoutDirty = true;
    }

    private static void syncDraft() {
        if (nativeReady && CoachInput.node()==node && !draft.equals(CoachInput.text())) {
            draft=CoachInput.text();
            notice="";
        }
    }

    static synchronized void detach() {
        if (!nativeReady) return;
        syncDraft();
        editorLines.clear();
        editorValue="";
        editorCaret=-1;
        layoutDirty=true;
        CoachInput.hide();
        nativeReady=false;
    }

    static synchronized boolean submit(long at, String value) {
        if (at!=node || !visible() || pending!=0) return false;
        String question=clean(value,QUESTION_LIMIT+1);
        if (question.isEmpty() || question.codePointCount(0,question.length())>QUESTION_LIMIT) return false;
        draft=question;
        send();
        return pending!=0;
    }

    static synchronized void hotkeys() {
        if (!SteamSupport.show || !SteamSupport.zh() || !SteamSupport.hasGame()) { detach(); return; }
        if (Gdx.input.isKeyJustPressed(Input.Keys.F6)) open = !open;
        if (!open) { detach(); return; }
        syncDraft();
        if (pending != 0 && System.nanoTime() - deadline >= 0) {
            pending = 0;
            if (draft.isEmpty()) setDraft(pendingQuestion);
            pendingQuestion = "";
            notice = "等待超时。已发出的请求可能计费。";
            layoutDirty = true;
        }
        if (nativeReady && CoachInput.composing()) return;
        if (Gdx.input.isKeyJustPressed(Input.Keys.PAGE_UP)) scrollPage(-1);
        if (Gdx.input.isKeyJustPressed(Input.Keys.PAGE_DOWN)) scrollPage(1);
        if (Gdx.input.isKeyJustPressed(Input.Keys.F1)) {
            setDraft("");
            return;
        }
        if (Gdx.input.isKeyJustPressed(Input.Keys.F2)) {
            setDraft(FIRST);
            return;
        }
        if (Gdx.input.isKeyJustPressed(Input.Keys.F3)) {
            setDraft(FOLLOW);
            return;
        }
        if (Gdx.input.isKeyJustPressed(Input.Keys.F4)) {
            if (Gdx.input.isKeyPressed(Input.Keys.ALT_LEFT) || Gdx.input.isKeyPressed(Input.Keys.ALT_RIGHT)) return;
            try {
                String pasted = clean(Gdx.app.getClipboard().getContents(), QUESTION_LIMIT + 1);
                if (pasted.codePointCount(0, pasted.length()) > QUESTION_LIMIT) {
                    setDraft("");
                    notice = "问题超过 800 字，请缩短后再粘贴。";
                } else {
                    setDraft(pasted);
                    if (draft.isEmpty()) notice = "剪贴板没有文本。";
                }
            } catch (RuntimeException unavailable) {
                setDraft("");
                notice = "无法读取剪贴板。";
            }
            return;
        }
        if (Gdx.input.isKeyJustPressed(Input.Keys.F5)) submit(node,draft);
    }

    private static void setDraft(String value) {
        draft = value;
        if (nativeReady && CoachInput.node()==node) CoachInput.replace(node,value);
        notice = "";
        draftPage.reset();
        layoutDirty = true;
    }

    private static void scrollPage(int direction) {
        Page page = !nativeReady && !draft.isEmpty() ? draftPage : conversationPage;
        page.turn(direction);
    }

    private static void send() {
        if (pending != 0 || draft.isEmpty()) return;
        if (node == 0) {
            notice = "请等待当前决策同步。";
            return;
        }
        long request = ++sequence;
        String encoded = Base64.getEncoder().encodeToString(draft.getBytes(StandardCharsets.UTF_8));
        if (!SteamSupport.askCoach("@coach " + node + " " + request + " " + encoded)) {
            notice = "本机通道忙，请稍后按 F5。";
            return;
        }
        pendingQuestion = draft;
        pending = request;
        deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(165);
        conversationPage.reset();
        setDraft("");
    }

    private static void wrap(List<Row> target, BitmapFont font, float width, String text, Color color) {
        StringBuilder current = new StringBuilder();
        for (int i = 0; i < text.length();) {
            int cp = text.codePointAt(i);
            i += Character.charCount(cp);
            if (cp == '\n') {
                target.add(new Row(current.toString(), color));
                current.setLength(0);
                continue;
            }
            // The base game's CJK font is a BMP atlas. Substitute for unsupported supplementary glyphs.
            char ch = cp > Character.MAX_VALUE ? '?' : (char) cp;
            current.append(ch);
            if (current.length() > 1 && FontHelper.getWidth(font, current.toString(), 1f) > width) {
                current.setLength(current.length() - 1);
                target.add(new Row(current.toString(), color));
                current.setLength(0);
                if (ch != ' ') current.append(ch);
            }
        }
        if (current.length() != 0) target.add(new Row(current.toString(), color));
    }

    private static void layout(BitmapFont font, float width) {
        if (!layoutDirty && lastFont == font && lastWidth == width) return;
        rows.clear();
        latestAnswer = 0;
        for (Message message : messages) {
            wrap(rows, font, width, "你  " + message.question, ACCENT);
            latestAnswer = rows.size();
            wrap(rows, font, width, "教练  " + message.answer.replace("**", "").replace("`", ""), BODY);
            rows.add(new Row("", BODY));
        }
        if (pending != 0) {
            wrap(rows, font, width, "你  " + pendingQuestion, ACCENT);
            latestAnswer = rows.size();
            rows.add(new Row("教练正在分析…", GOLD));
        }
        preview.clear();
        if (!nativeReady && !draft.isEmpty()) wrap(preview, font, width, draft, BODY);
        layoutDirty = false;
        lastFont = font;
        lastWidth = width;
    }

    private static void connect(float left,float bottom,float right,float height,float send,float panelTop) {
        if (nativeFailed) return;
        try {
            boolean attached=CoachInput.game(Math.round(left),Math.round(Settings.HEIGHT-bottom-height),
                    Math.round(right),Math.round(Settings.HEIGHT-bottom),Math.round(send),
                    Settings.WIDTH,Settings.HEIGHT,Math.round(Settings.HEIGHT-panelTop),node,draft);
            if (!attached) throw new IllegalStateException();
            nativeReady=true;
            syncDraft();
        } catch (ReflectiveOperationException | RuntimeException | LinkageError unavailable) {
            nativeFailed=true;
            detach();
        }
    }

    private static void editor(SpriteBatch sb,BitmapFont font,float left,float base,float right,
                               float height,float send,float line,float scale) {
        boolean focus=CoachInput.editing();
        boolean enabled=node>0 && !draft.trim().isEmpty() && pending==0 && !CoachInput.composing();
        box(sb,focus ? ACCENT : EDGE,left,base,send-left-8*scale,height);
        box(sb,INPUT,left+2*scale,base+2*scale,send-left-12*scale,height-4*scale);
        box(sb,enabled ? SEND : INPUT,send,base,right-send,height);
        String label=pending!=0 ? "等待中" : "发送";
        draw(sb,font,label,send+(right-send-FontHelper.getWidth(font,label,1f))/2,
                base+height/2+line*0.42f,enabled ? BODY : MUTED);
        float width=send-left-30*scale;
        float top=base+height-8*scale;
        String before=CoachInput.before();
        String input=before+(focus ? "|" : "")+CoachInput.after();
        if (draft.isEmpty() && !CoachInput.composing()) {
            caption(sb,font,left+10*scale,top,width,line,focus ? "请输入问题，回车换行" : "点这里输入中文问题",focus ? ACCENT : MUTED);
            return;
        }
        if (!input.equals(editorValue) || editorFont!=font || editorWidth!=width || editorCaret!=before.length()) {
            editorValue=input; editorFont=font; editorWidth=width; editorCaret=before.length();
            editorLines.clear();
            wrap(editorLines,font,width,input,BODY);
            List<Row> prefix=new ArrayList<>();
            wrap(prefix,font,width,before+"|",BODY);
            editorRow=Math.min(editorLines.size(),prefix.size());
        }
        int capacity=Math.max(1,(int)((height-12*scale)/line));
        int start=Math.max(0,editorRow-capacity);
        for(int i=start;i<Math.min(start+capacity,editorLines.size());i++)
            draw(sb,font,editorLines.get(i).value,left+10*scale,top-(i-start)*line,BODY);
    }

    static synchronized void render(SpriteBatch sb, BitmapFont header, BitmapFont font) {
        if (!visible()) return;
        float scale = Settings.scale;
        float right = Settings.WIDTH - 22 * scale;
        float width = Math.min(580 * scale, Settings.WIDTH * 0.48f);
        float top = Settings.HEIGHT - 150 * scale;
        float bottom = Math.min(130 * scale, Settings.HEIGHT * 0.13f);
        float x = right - width;
        float padding = 16 * scale;
        float textWidth = width - 2 * padding;
        float line = Math.max(font.getLineHeight() * 1.12f, 23 * scale);
        float left = x + padding;
        float inputBase=bottom+padding+2.25f*line;
        float inputHeight=3*line+14*scale;
        float send=right-padding-100*scale;
        connect(left,inputBase,right-padding,inputHeight,send,top);
        layout(font, textWidth);
        Color original = new Color(sb.getColor());
        try {
            box(sb, PANEL, x, bottom, width, top - bottom);
            box(sb, EDGE, x, bottom, 2 * scale, top - bottom);
            box(sb, EDGE, x, top - 2 * scale, width, 2 * scale);
            draw(sb, header, "SpireInsight  教练", left, top - padding, ACCENT);
            FontHelper.renderFontRightTopAligned(sb, font, "F6 收起", right - padding, top - padding, MUTED);
            float y = top - padding - Math.max(header.getLineHeight() + 6 * scale, line * 1.45f);
            y = caption(sb, font, left, y, textWidth, line,
                    context.isEmpty() ? "等待铁甲战士的可用决策" : context, MUTED);
            y = caption(sb, font, left, y, textWidth, line,
                    "发送将调用模型，最多 3 次请求，可能计费", GOLD);
            y = caption(sb, font, left, y, textWidth, line,
                    "发送问题、近期对话、可见局面和工具摘要", MUTED);
            y -= 5 * scale;
            box(sb, EDGE, left, y, textWidth, scale);
            y -= 7 * scale;

            float footer = nativeReady ? inputBase+inputHeight+line : bottom + padding + 4 * line;
            boolean drafting = !nativeReady && !draft.isEmpty();
            List<Row> visibleRows = drafting ? preview : rows;
            if (drafting) {
                draw(sb, font, "问题预览", left, y, GOLD);
                y -= line;
            }
            int capacity = Math.max(0, (int)((y - footer) / line));
            Page page = drafting ? draftPage : conversationPage;
            int first = page.layout(visibleRows.size(), capacity, drafting ? 0 : latestAnswer);
            int end = Math.min(visibleRows.size(), first + capacity);
            for (int i = first; i < end; i++) {
                Row row = visibleRows.get(i);
                draw(sb, font, row.value, left, y, row.color);
                y -= line;
            }
            if (visibleRows.isEmpty() && capacity > 0) {
                caption(sb, font, left, y, textWidth, line,
                        nativeReady ? "点下方输入框提问，或按 F2 比较当前打法。" : "按 F2 预填问题，或按 F4 粘贴。", MUTED);
            }
            if (visibleRows.size() > capacity && capacity > 0) {
                String position = (first + 1) + "–" + end + " / " + visibleRows.size();
                FontHelper.renderFontRightTopAligned(sb, font, position, right - padding, footer + line * 0.5f, GOLD);
            }
            box(sb, EDGE, left, footer - line * 0.45f, textWidth, scale);
            if (nativeReady) {
                editor(sb,font,left,inputBase,right-padding,inputHeight,send,line,scale);
                String hint=CoachInput.editing() ? "Esc 退出输入   F1 清空   F5 发送" : "F2 比较   F3 追问   F4 粘贴   F5 发送";
                caption(sb,font,left,inputBase-5*scale,textWidth,line,hint,ACCENT);
                String status=CoachInput.tooLong() ? "最多 800 字" : !notice.isEmpty() ? notice : "PgUp / PgDn 翻页";
                caption(sb,font,left,inputBase-line-6*scale,textWidth,line,status,MUTED);
                return;
            }
            float foot = footer - line * 0.75f;
            draw(sb, font, "F2 比较   F3 追问   F4 粘贴   F5 发送", left, foot, ACCENT);
            draw(sb, font, "PgUp / PgDn 翻页   F1 清空草稿", left, foot - line, MUTED);
            if (!notice.isEmpty()) caption(sb, font, left, bottom + padding, textWidth, line, notice, GOLD);
        } finally {
            sb.setColor(original);
        }
    }

    private static String clipped(BitmapFont font, float width, String text) {
        int end = text.length();
        while (end > 0 && FontHelper.getWidth(font, text.substring(0, end) + "…", 1f) > width) end--;
        return text.substring(0, end) + "…";
    }

    private static float caption(SpriteBatch sb, BitmapFont font, float x, float y,
                                 float width, float line, String value, Color color) {
        if (FontHelper.getWidth(font, value, 1f) > width) value = clipped(font, width, value);
        draw(sb, font, value, x, y, color);
        return y - line;
    }

    private static void draw(SpriteBatch sb, BitmapFont font, String value, float x, float y, Color color) {
        if (!value.isEmpty()) FontHelper.renderFontLeftTopAligned(sb, font, value, x, y, color);
    }

    private static void box(SpriteBatch sb, Color color, float x, float y, float width, float height) {
        sb.setColor(color);
        sb.draw(ImageMaster.WHITE_SQUARE_IMG, x, y, width, height);
        sb.setColor(Color.WHITE);
    }
}
