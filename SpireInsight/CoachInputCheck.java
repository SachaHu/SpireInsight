package selfsts.bridge;

import com.sun.jna.Native;
import com.sun.jna.Pointer;
import com.sun.jna.WString;
import com.sun.jna.win32.StdCallLibrary;

/** Standalone integration test. Uses only a private, hidden test window. */
final class CoachInputCheck {
    private static final int WM_CHAR = 0x0102;
    private static final int WM_LBUTTONDOWN = 0x0201;
    private static final int WM_LBUTTONUP = 0x0202;
    private static final int WS_POPUP = 0x80000000;
    private static final int GWLP_WNDPROC = -4;
    private static final long NODE = 73;

    interface User32 extends StdCallLibrary {
        Pointer CreateWindowExW(int extendedStyle, WString windowClass, WString title, int style,
                                int x, int y, int width, int height, Pointer parent,
                                Pointer menu, Pointer instance, Pointer parameter);
        int DestroyWindow(Pointer window);
        Pointer SendMessageW(Pointer window, int message, Pointer wParam, Pointer lParam);
        Pointer GetWindowLongPtrW(Pointer window, int index);
        int GetWindowLongW(Pointer window, int index);
    }

    private static final User32 USER32 =
            (User32) Native.loadLibrary("user32", User32.class);

    private static void require(boolean passed, String description) {
        if (!passed) throw new AssertionError(description);
    }

    private static void message(Pointer window, int type, int value, int detail) {
        USER32.SendMessageW(window, type, new Pointer(value), new Pointer(detail));
    }

    private static void click(Pointer window, int x, int y) {
        int position = (y << 16) | x;
        message(window, WM_LBUTTONDOWN, 1, position);
        message(window, WM_LBUTTONUP, 0, position);
    }

    private static void type(Pointer window, String text) {
        for (int i = 0; i < text.length(); ++i) {
            message(window, WM_CHAR, text.charAt(i), 1);
        }
    }

    private static long windowProcedure(Pointer window) {
        if (Native.POINTER_SIZE == 4) return USER32.GetWindowLongW(window, GWLP_WNDPROC);
        return Pointer.nativeValue(USER32.GetWindowLongPtrW(window, GWLP_WNDPROC));
    }

    static void run() throws Exception {
        SteamSupport.calls=0;
        SteamSupport.sent=null;
        CoachPanelCheck.response(NODE,0,"测试节点");
        Pointer window = USER32.CreateWindowExW(0, new WString("STATIC"),
                new WString("SpireInsight input test"), WS_POPUP, 0, 0, 320, 240,
                null, null, null, null);
        require(window != null, "could not create hidden test window");
        try {
            long originalProcedure = windowProcedure(window);
            require(originalProcedure != 0, "could not read original window procedure");
            require(CoachInput.show(window, 20, 130, 300, 200, 240, 320, 240, NODE, ""),
                    "could not attach editor");
            require(windowProcedure(window) != originalProcedure, "editor did not install its window procedure");
            require(!CoachInput.editing(), "editor captured input before a click");
            type(window, "甲");
            require(CoachInput.text().isEmpty(), "unfocused character entered the draft");

            click(window, 60, 160);
            require(CoachInput.editing(), "editor did not focus on click");
            message(window, 0x10d, 0, 0); // composing, not committed
            type(window, "fangyu\r");
            click(window, 270, 160);
            require(SteamSupport.calls == 0 && CoachInput.text().isEmpty(), "candidate selection leaked");
            message(window, 0x10e, 0, 0);
            type(window, "为什么先防御甲\b？");
            require(CoachInput.text().equals("为什么先防御？"), "Chinese text or backspace failed");
            type(window, "\r");
            require(SteamSupport.calls == 0, "Enter submitted a question");
            require(CoachInput.text().trim().equals("为什么先防御？"), "Enter corrupted the draft");

            click(window, 270, 160);
            require(SteamSupport.calls == 1, "click did not submit exactly once");
            String[] fields=SteamSupport.sent.split(" ",4);
            require(fields[0].equals("@coach") && Long.parseLong(fields[1])==NODE, "wrong node");
            String question=new String(java.util.Base64.getDecoder().decode(fields[3]),java.nio.charset.StandardCharsets.UTF_8);
            require(question.trim().equals("为什么先防御？"), "submitted text differs from draft");

            click(window, 60, 160);
            type(window, "重复点击");
            click(window, 270, 160);
            require(SteamSupport.calls==1, "pending request was sent twice");
            CoachPanelCheck.response(NODE,Long.parseLong(fields[2]),"完成");
            type(window, "旧草稿");
            message(window, WM_LBUTTONDOWN, 1, (160 << 16) | 270);
            CoachPanelCheck.response(NODE+1,0,"下一处");
            CoachInput.show(window, 20, 130, 300, 200, 240, 320, 240, NODE+1, "");
            message(window, WM_LBUTTONUP, 0, (160 << 16) | 270);
            require(SteamSupport.calls==1 && CoachInput.text().isEmpty(), "stale click survived node change");
            click(window, 60, 160);
            message(window,0x286,'防',0);
            type(window,"御");
            message(window,0x100,37,0);
            type(window,"甲");
            require(CoachInput.text().equals("防甲御"),"caret insertion failed");
            message(window,0x100,46,0);
            require(CoachInput.text().equals("防甲"),"delete failed");
            type(window,new String(new char[810]).replace('\0','甲'));
            require(CoachInput.tooLong() && CoachInput.text().length()==800,"question limit");
            message(window,0x100,27,0);
            require(!CoachInput.editing(),"Escape did not release input");
            CoachInput.hide();
            require(!CoachInput.editing(), "editor retained focus after hiding");
            require(windowProcedure(window) == originalProcedure, "hide did not restore the window procedure");
            click(window, 60, 160);
            type(window, "乙");
            click(window, 270, 160);
            require(!CoachInput.editing() && SteamSupport.calls == 1, "hidden editor intercepted input");
            System.out.println("Coach input: hidden Win32 window, Chinese text, correction, Enter and click-send passed");
        } finally {
            CoachInput.hide();
            USER32.DestroyWindow(window);
        }
    }
}
