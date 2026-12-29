package tw.hsr.dispatch;

import android.view.Surface;

interface IGameScreen {
    void destroy() = 16777114;
    int open(in Surface surface, String game) = 1;
    boolean launch() = 2;
    void close() = 3;
}
