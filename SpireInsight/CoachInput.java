package selfsts.bridge;

import com.sun.jna.Memory;
import com.sun.jna.Native;
import com.sun.jna.Pointer;
import com.sun.jna.win32.StdCallLibrary;
import java.lang.reflect.Method;
import org.lwjgl.opengl.Display;

/** Window-local IME editor. The GL window keeps focus even in exclusive fullscreen.
 * Only the display thread touches these fields. No global keyboard or mouse listener. */
final class CoachInput {
    public interface WindowProc extends StdCallLibrary.StdCallCallback {
        Pointer invoke(Pointer window, int message, Pointer w, Pointer l, Pointer id, Pointer data);
    }
    interface Controls extends StdCallLibrary {
        int SetWindowSubclass(Pointer h, WindowProc callback, Pointer id, Pointer data);
        int RemoveWindowSubclass(Pointer h, WindowProc callback, Pointer id);
        Pointer DefSubclassProc(Pointer h, int message, Pointer w, Pointer l);
    }
    interface User extends StdCallLibrary {
        int GetClientRect(Pointer h, int[] rect);
        int GetWindowThreadProcessId(Pointer h, int[] pid);
        Pointer SetCapture(Pointer h);
        int ReleaseCapture();
        Pointer GetCapture();
    }
    interface Kernel extends StdCallLibrary { int GetCurrentThreadId(); }
    interface Ime extends StdCallLibrary {
        Pointer ImmGetContext(Pointer h);
        int ImmReleaseContext(Pointer h, Pointer ctx);
        int ImmGetCompositionStringW(Pointer ctx, int index, Pointer buffer, int size);
        int ImmSetCandidateWindow(Pointer ctx, int[] form);
        int ImmNotifyIME(Pointer ctx, int action, int index, int value);
    }

    private static final Controls WIN = (Controls)Native.loadLibrary("comctl32",Controls.class);
    private static final User USER = (User)Native.loadLibrary("user32",User.class);
    private static final Kernel KERNEL = (Kernel)Native.loadLibrary("kernel32",Kernel.class);
    private static final Ime IME = (Ime)Native.loadLibrary("imm32",Ime.class);
    private static final Pointer ID = new Pointer(0x5349);
    private static final WindowProc PROC = CoachInput::message;
    private static Pointer hwnd;
    private static int x0,y0,x1,y1,button,panelTop,canvasW,canvasH;
    private static int clientW,clientH;
    private static String text="", composing="";
    private static boolean editing, imeActive, down, armed, tooLong;
    private static long node, pressedNode;
    private static int caret;
    private static final boolean[] keys = new boolean[256];
    private static boolean rightDown, middleDown;

    static Pointer gameWindow() throws ReflectiveOperationException {
        Method method = Display.class.getDeclaredMethod("getImplementation");
        method.setAccessible(true);
        Object impl = method.invoke(null);
        if (!impl.getClass().getName().equals("org.lwjgl.opengl.WindowsDisplay")) return null;
        Method handle = impl.getClass().getDeclaredMethod("getHwnd");
        handle.setAccessible(true);
        return new Pointer((Long)handle.invoke(impl));
    }

    static boolean game(int left,int top,int right,int bottom,int sendLeft,int width,int height,
                        int panel,long current,String draft) throws ReflectiveOperationException {
        boolean ok = show(hwnd==null ? gameWindow() : hwnd,left,top,right,bottom,sendLeft,width,height,current,draft);
        panelTop=panel;
        return ok;
    }

    static boolean show(Pointer h,int left,int top,int right,int bottom,int sendLeft,
                        int width,int height,long current,String draft) {
        if (h==null || width<=0 || height<=0) return false;
        if (!h.equals(hwnd)) {
            hide();
            if (USER.GetWindowThreadProcessId(h,null)!=KERNEL.GetCurrentThreadId()) return false;
            if (WIN.SetWindowSubclass(h,PROC,ID,null)==0) return false;
            hwnd=h;
            replace(current,draft);
        }
        if (node!=current) {
            blur();
            armed=false;
            replace(current,draft);
        }
        x0=left; y0=top; x1=right; y1=bottom; button=sendLeft;
        panelTop=top; canvasW=width; canvasH=height;
        return true;
    }

    static void hide() {
        if (hwnd==null) return;
        blur();
        if (down && hwnd.equals(USER.GetCapture())) USER.ReleaseCapture();
        down=armed=rightDown=middleDown=false;
        java.util.Arrays.fill(keys,false);
        WIN.RemoveWindowSubclass(hwnd,PROC,ID);
        hwnd=null;
        replace(0,"");
    }

    static boolean editing() { return editing; }
    static boolean composing() { return imeActive || !composing.isEmpty(); }
    static boolean tooLong() { return tooLong; }
    static long node() { return node; }
    static String text() { return text; }
    static String before() { return text.substring(0,caret)+composing; }
    static String after() { return text.substring(caret); }
    static void replace(long current,String value) {
        node=current; text=value; caret=value.length(); tooLong=false;
    }
    private static void blur() {
        editing=false;
        if (composing()) {
            Pointer ctx=IME.ImmGetContext(hwnd);
            if (ctx!=null) {
                try { IME.ImmNotifyIME(ctx,0x15,4,0); } // CPS_CANCEL
                finally { IME.ImmReleaseContext(hwnd,ctx); }
            }
        }
        composing=""; imeActive=false;
    }
    private static void insert(String chars) {
        String next=text.substring(0,caret)+chars+text.substring(caret);
        tooLong=next.codePointCount(0,next.length())>800;
        if (!tooLong) { text=next; caret+=chars.length(); }
    }
    private static void erase(boolean back) {
        int start=back && caret>0 ? text.offsetByCodePoints(caret,-1) : caret;
        int end=!back && caret<text.length() ? text.offsetByCodePoints(caret,1) : caret;
        text=text.substring(0,start)+text.substring(end);
        caret=start; tooLong=false;
    }
    private static String readIme(Pointer ctx,int flag) {
        int n=IME.ImmGetCompositionStringW(ctx,flag,null,0);
        if (n<=0 || n>8192) return "";
        Memory data=new Memory(n+2);
        int actual=IME.ImmGetCompositionStringW(ctx,flag,data,n);
        return actual<=0 ? "" : new String(data.getByteArray(0,actual),java.nio.charset.StandardCharsets.UTF_16LE);
    }
    private static boolean composition(int flags) {
        Pointer ctx=IME.ImmGetContext(hwnd);
        if (ctx==null) return false;
        try {
            // GCS_RESULTSTR is committed text. GCS_COMPSTR stays provisional.
            if ((flags&0x800)!=0) {
                insert(readIme(ctx,0x800));
                composing=""; imeActive=false;
            }
            if ((flags&8)!=0) composing=readIme(ctx,8);
            int x=x0*clientW/canvasW, y=y1*clientH/canvasH;
            IME.ImmSetCandidateWindow(ctx,new int[]{0,0x40,x,y,0,0,0,0});
            return true;
        } finally { IME.ImmReleaseContext(hwnd,ctx); }
    }

    private static boolean mouse(int m,int pos) {
        int[] rect=new int[4];
        if (USER.GetClientRect(hwnd,rect)==0 || rect[2]<=0 || rect[3]<=0) return false;
        clientW=rect[2]; clientH=rect[3];
        int x=(short)pos*canvasW/clientW, y=(short)(pos>>>16)*canvasH/clientH;
        boolean in=x>=x0 && x<x1 && y>=panelTop && y<y1;
        boolean onSend=in && y>=y0 && x>=button;
        if (m==0x202) { // WM_LBUTTONUP
            if (!down) return false;
            boolean submit=armed && onSend && pressedNode==node && !composing();
            down=armed=false;
            if (hwnd.equals(USER.GetCapture())) USER.ReleaseCapture();
            if (submit && CoachPanel.submit(node,text)) { replace(node,""); blur(); }
            return true;
        }
        if (!in && !editing) return false;
        down=true;
        pressedNode=node;
        armed=onSend && !composing();
        USER.SetCapture(hwnd);
        if (in && y>=y0 && !onSend) editing=true;
        else if (!onSend) blur(); // first click outside only dismisses the editor
        return true;
    }

    private static boolean consume(int m,int key,int data) {
        if (m==0x8 || m==0x1f) {
            blur();
            down=armed=rightDown=middleDown=false;
            java.util.Arrays.fill(keys,false);
            return false;
        }
        if (m==0x215) { down=armed=false; return false; }
        if (m==0x201 || m==0x202 || m==0x203) return mouse(m,data);
        if (m==0x101 && key>=0 && key<keys.length) {
            boolean owned=keys[key];
            keys[key]=false;
            return owned;
        }
        if (m==0x205 && rightDown) { rightDown=false; return true; }
        if (m==0x208 && middleDown) { middleDown=false; return true; }
        if (!editing) return false;
        switch (m) {
            case 0x204: case 0x206: rightDown=true; return true;
            case 0x207: case 0x209: middleDown=true; return true;
            case 0x20a: case 0x20e: return true; // Don't scroll the underlying game while typing.
            case 0x10d: imeActive=true; return true; // WM_IME_STARTCOMPOSITION
            case 0x10e: imeActive=false; composing=""; return true;
            case 0x10f: return composition(data);
            case 0x286: // WM_IME_CHAR fallback for older IMEs
            case 0x102: // WM_CHAR, translated by the game's Windows event loop
                if (composing() && m==0x102) return true;
                if (key==8) erase(true);
                else if (key==13) insert("\n");
                else if (!Character.isISOControl(key)) insert(String.valueOf((char)key));
                return true;
            case 0x100: // WM_KEYDOWN
                if (key>=0x70 && key<=0x7b) return false; // keep F1-F12
                if (key>=0 && key<keys.length && (data & 0x40000000)==0) keys[key]=true;
                if (!composing()) {
                    if (key==27) blur();
                    else if (key==37 && caret>0) caret=text.offsetByCodePoints(caret,-1);
                    else if (key==39 && caret<text.length()) caret=text.offsetByCodePoints(caret,1);
                    else if (key==36) caret=0;
                    else if (key==35) caret=text.length();
                    else if (key==46) erase(false);
                }
                return true;
            default: return false;
        }
    }

    public static Pointer message(Pointer h,int msg,Pointer w,Pointer l,Pointer id,Pointer data) {
        try {
            if (h.equals(hwnd)) {
                if (msg==0x82) hide(); // WM_NCDESTROY
                else if (consume(msg,(int)Pointer.nativeValue(w),(int)Pointer.nativeValue(l))) return null;
            }
        } catch (RuntimeException | LinkageError problem) {
            editing=armed=false;
        }
        return WIN.DefSubclassProc(h,msg,w,l);
    }
}
