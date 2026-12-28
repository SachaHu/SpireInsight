package selfsts.bridge;
import com.badlogic.gdx.Gdx;
import com.badlogic.gdx.Input;
import com.badlogic.gdx.Application;
import com.badlogic.gdx.utils.Clipboard;
import java.lang.reflect.Proxy;
import java.nio.charset.StandardCharsets;
import java.util.Base64;
import java.util.List;
final class CoachPanelCheck {
    static int key;
    static boolean alt;
    static int reads;
    static String clipboard = "怎样比较防御？";
    static void check(boolean x) { if (!x) throw new AssertionError(); }
    static void press(int k) { key = k; CoachPanel.hotkeys(); key = -1; }
    static void response(long node, long request, String text) {
        CoachPanel.receive("@coach " + node + " " + request + " " + Base64.getEncoder().encodeToString(text.getBytes(StandardCharsets.UTF_8)));
    }
    static Object field(String field) throws Exception {
        java.lang.reflect.Field f = CoachPanel.class.getDeclaredField(field);
        f.setAccessible(true);
        return f.get(null);
    }
    static void checkPaging() {
        CoachPanel.Page page = new CoachPanel.Page();
        // The latest answer starts on the third row and spans multiple six-row pages.
        check(page.layout(15, 6, 2) == 2);
        page.turn(1);
        check(page.layout(15, 6, 2) == 8);
        page.turn(1);
        check(page.layout(15, 6, 2) == 9);
        page.turn(-1);
        check(page.layout(15, 6, 2) == 3);
        page.turn(-1);
        check(page.layout(15, 6, 2) == 0);
        // A newly arrived reply resets browsing, even if the user was reading older turns.
        page.reset();
        check(page.layout(30, 6, 16) == 16);
        // A narrower layout recomputes the anchor until the user pages away.
        check(page.layout(36, 5, 20) == 20);
        page.turn(1);
        check(page.layout(36, 5, 20) == 25);
        CoachPanel.Page draft = new CoachPanel.Page();
        check(draft.layout(15, 6, 0) == 0);
        draft.turn(1);
        check(draft.layout(15, 6, 0) == 6);
        draft.reset();
        check(draft.layout(15, 6, 0) == 0);
        check(page.layout(36, 5, 20) == 25);
    }
    public static void main(String[] args) throws Exception {
        checkPaging();
        Gdx.input = (Input) Proxy.newProxyInstance(Input.class.getClassLoader(), new Class<?>[]{ Input.class },
                (p, method, args1) -> method.getName().equals("isKeyJustPressed") ?
                Integer.valueOf(key).equals(args1[0]) : alt);
        Gdx.app = (Application) Proxy.newProxyInstance(Application.class.getClassLoader(), new Class<?>[]{ Application.class },
                (p, method, args1) -> new Clipboard() {
                    public String getContents() { reads++; return clipboard; }
                    public void setContents(String value) { throw new AssertionError(); }
                });
        response(1, 0, "第一处");
        press(Input.Keys.F6);
        press(Input.Keys.F2);
        check(SteamSupport.sent == null && reads == 0);
        press(Input.Keys.F1);
        press(Input.Keys.F5);
        check(SteamSupport.sent == null);
        alt = true;
        press(Input.Keys.F4);
        check(reads == 0);
        alt = false;
        press(Input.Keys.F4);
        check(reads == 1 && SteamSupport.sent == null);
        press(Input.Keys.F5);
        String[] sent = SteamSupport.sent.split(" ", 4);
        check(sent[1].equals("1") && sent[2].equals("1"));
        check(new String(Base64.getDecoder().decode(sent[3]), StandardCharsets.UTF_8).equals(clipboard));
        response(2, 0, "第二处");
        response(1, 1, "旧回复");
        check(((List<?>) field("messages")).isEmpty());
        press(Input.Keys.F3);
        press(Input.Keys.F5);
        CoachPanel.Page conversation = (CoachPanel.Page) field("conversationPage");
        check(conversation.layout(15, 6, 2) == 2);
        press(Input.Keys.PAGE_DOWN);
        check(conversation.layout(15, 6, 2) == 8);
        response(2, 2, "新回复");
        check(((List<?>) field("messages")).size() == 1);
        check(conversation.layout(15, 6, 2) == 2);
        CoachInputCheck.run();
        SteamSupport.show = false;
        press(Input.Keys.F4);
        check(reads == 1 && !CoachPanel.visible());
        CoachPanel.reset();
        check(!CoachPanel.visible() && ((List<?>) field("messages")).isEmpty());
        System.out.println("Coach panel: preview, confirmation, UTF-8, Alt guard, paging, stale response, hide and reset all passed");
    }
}

// Standalone test double, never bundled into the mod.

final class SteamSupport {
    static boolean show = true;
    static String sent;
    static int calls;
    static boolean zh() { return true; }
    static boolean hasGame() { return true; }
    static boolean askCoach(String line) { ++calls; sent = line; return true; }
}
