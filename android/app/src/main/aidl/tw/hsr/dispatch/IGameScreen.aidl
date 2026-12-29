package tw.hsr.dispatch;

import android.view.Surface;

interface IGameScreen {
    void destroy() = 16777114;
    int open(in Surface surface, String game, IBinder owner) = 1;
    boolean launch() = 2;
    void close() = 3;
    boolean visible() = 4;
    boolean begin() = 5;
    boolean touch(in float[] points, int time, int hold) = 6;
    boolean steer(in float[] points) = 7;
    void cancel() = 8;
}
