package com.phoneaudio.bridge;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioRecord;
import android.media.AudioTrack;
import android.media.MediaRecorder;
import android.media.audiofx.AudioEffect;
import android.media.audiofx.NoiseSuppressor;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;

import java.io.BufferedInputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.EOFException;
import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.util.ArrayList;
import java.util.List;

/**
 * Dịch vụ chạy nền: gửi âm thanh micro của điện thoại lên máy tính (kênh 'M')
 * và nhận âm thanh của máy tính về phát trên loa điện thoại (kênh 'S').
 *
 * Giao thức (TCP, điện thoại là client, máy tính là server):
 *   Điện thoại gửi header 9 byte: "PAB1" + 1 byte loại ('M' hoặc 'S') + int32 big-endian tần số lấy mẫu.
 *   Sau đó là PCM 16-bit little-endian, 1 kênh (mono).
 *   'M': điện thoại -> máy tính.  'S': máy tính -> điện thoại.
 */
public class AudioService extends Service {

    public static final String EXTRA_HOST = "host";
    public static final String EXTRA_PORT = "port";
    public static final String EXTRA_MIC = "mic";
    public static final String EXTRA_SPEAKER = "speaker";

    private static final String CHANNEL_ID = "bridge";
    private static final int NOTIFICATION_ID = 1;
    private static final int SPEAKER_SAMPLE_RATE = 48000;
    private static final byte[] MAGIC = {'P', 'A', 'B', '1'};

    public static final int PORT = 55555;
    public static final int DISCOVERY_PORT = 55556;

    public static final int STATE_OFF = 0;
    public static final int STATE_CONNECTING = 1;
    public static final int STATE_CONNECTED = 2;
    public static final int STATE_ERROR = 3;

    private static volatile boolean running = false;
    private static volatile String micStatus = "";
    private static volatile String speakerStatus = "";
    private static volatile int micState = STATE_OFF;
    private static volatile int speakerState = STATE_OFF;
    private static volatile float micLevel = 0f;

    private Thread micThread;
    private Thread speakerThread;
    private volatile Socket micSocket;
    private volatile Socket speakerSocket;
    private PowerManager.WakeLock wakeLock;
    private WifiManager.WifiLock wifiLock;

    public static boolean isRunning() {
        return running;
    }

    public static int micState() {
        return running ? micState : STATE_OFF;
    }

    public static int speakerState() {
        return running ? speakerState : STATE_OFF;
    }

    public static String micStatus() {
        return running ? micStatus : "";
    }

    public static String speakerStatus() {
        return running ? speakerStatus : "";
    }

    /** Mức âm micro gần nhất, 0..1. */
    public static float micLevel() {
        return running && micState == STATE_CONNECTED ? micLevel : 0f;
    }

    private static void setMic(int state, String text) {
        micState = state;
        micStatus = text;
    }

    private static void setSpeaker(int state, String text) {
        speakerState = state;
        speakerStatus = text;
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null) {
            stopSelf();
            return START_NOT_STICKY;
        }
        if (running) {
            return START_NOT_STICKY;
        }

        final String host = intent.getStringExtra(EXTRA_HOST);
        final int port = intent.getIntExtra(EXTRA_PORT, PORT);
        final boolean wantMic = intent.getBooleanExtra(EXTRA_MIC, true);
        final boolean wantSpeaker = intent.getBooleanExtra(EXTRA_SPEAKER, true);
        final boolean micAllowed = wantMic
                && checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;

        startInForeground(micAllowed, wantSpeaker);
        running = true;
        micLevel = 0f;
        if (!wantMic) {
            setMic(STATE_OFF, "Tắt");
        } else if (micAllowed) {
            setMic(STATE_CONNECTING, "Đang kết nối…");
        } else {
            setMic(STATE_ERROR, "Chưa được cấp quyền micro");
        }
        setSpeaker(wantSpeaker ? STATE_CONNECTING : STATE_OFF, wantSpeaker ? "Đang kết nối…" : "Tắt");
        acquireLocks();
        ensureMediaRouting();

        if (host == null || host.trim().isEmpty()) {
            if (wantMic) {
                setMic(STATE_ERROR, "Thiếu địa chỉ máy tính");
            }
            if (wantSpeaker) {
                setSpeaker(STATE_ERROR, "Thiếu địa chỉ máy tính");
            }
            return START_NOT_STICKY;
        }

        if (micAllowed) {
            micThread = new Thread(() -> micLoop(host.trim(), port), "bridge-mic");
            micThread.start();
        }
        if (wantSpeaker) {
            speakerThread = new Thread(() -> speakerLoop(host.trim(), port), "bridge-speaker");
            speakerThread.start();
        }
        return START_NOT_STICKY;
    }

    @Override
    public void onDestroy() {
        running = false;
        closeQuietly(micSocket);
        closeQuietly(speakerSocket);
        joinQuietly(micThread);
        joinQuietly(speakerThread);
        releaseLocks();
        ensureMediaRouting();
        setMic(STATE_OFF, "");
        setSpeaker(STATE_OFF, "");
        micLevel = 0f;
        if (Build.VERSION.SDK_INT >= 24) {
            stopForeground(STOP_FOREGROUND_REMOVE);
        }
        super.onDestroy();
    }

    // ------------------------------------------------------------------ micro

    private void micLoop(String host, int port) {
        while (running) {
            AudioRecord recorder = null;
            List<AudioEffect> effects = new ArrayList<>();
            Socket socket = null;
            try {
                recorder = createRecorder();
                enableEffects(recorder.getAudioSessionId(), effects);
                int rate = recorder.getSampleRate();
                socket = connect(host, port, 'M', rate);
                micSocket = socket;
                OutputStream out = socket.getOutputStream();
                recorder.startRecording();
                setMic(STATE_CONNECTED, "Đã kết nối, " + (rate / 1000) + " kHz"
                        + (effects.isEmpty() ? "" : ", có khử ồn"));
                byte[] buffer = new byte[rate / 100 * 2]; // 10 ms
                float level = 0f;
                while (running) {
                    int n = recorder.read(buffer, 0, buffer.length);
                    if (n < 0) {
                        throw new IOException("lỗi đọc micro (" + n + ")");
                    }
                    if (n > 0) {
                        out.write(buffer, 0, n);
                        int peak = 0;
                        for (int i = 0; i + 1 < n; i += 2) {
                            int s = (short) ((buffer[i] & 0xff) | (buffer[i + 1] << 8));
                            if (s < 0) {
                                s = -s;
                            }
                            if (s > peak) {
                                peak = s;
                            }
                        }
                        float now = Math.min(1f, peak / 20000f);
                        level = now > level ? now : level * 0.85f; // lên nhanh, xuống từ từ
                        micLevel = level;
                    }
                }
            } catch (Exception e) {
                micLevel = 0f;
                if (running) {
                    setMic(STATE_ERROR, shortMessage(e));
                }
            } finally {
                closeQuietly(socket);
                micSocket = null;
                for (AudioEffect effect : effects) {
                    try {
                        effect.release();
                    } catch (Exception ignored) {
                    }
                }
                if (recorder != null) {
                    try {
                        recorder.stop();
                    } catch (Exception ignored) {
                    }
                    recorder.release();
                }
            }
            sleepWhileRunning(1500);
        }
    }

    private AudioRecord createRecorder() throws IOException {
        // Dùng MIC thay vì VOICE_COMMUNICATION để Android giữ chế độ media (phát qua loa ngoài),
        // tránh bị chuyển nhầm sang chế độ gọi điện phát ra loa trong nhỏ tiếng.
        int[] sources = {MediaRecorder.AudioSource.MIC, MediaRecorder.AudioSource.DEFAULT};
        int[] rates = {48000, 16000};
        for (int source : sources) {
            for (int rate : rates) {
                int min = AudioRecord.getMinBufferSize(rate, AudioFormat.CHANNEL_IN_MONO,
                        AudioFormat.ENCODING_PCM_16BIT);
                if (min <= 0) {
                    continue;
                }
                AudioRecord recorder;
                try {
                    recorder = new AudioRecord(source, rate, AudioFormat.CHANNEL_IN_MONO,
                            AudioFormat.ENCODING_PCM_16BIT, Math.max(min, rate / 100 * 2 * 8));
                } catch (SecurityException | IllegalArgumentException e) {
                    continue;
                }
                if (recorder.getState() == AudioRecord.STATE_INITIALIZED) {
                    return recorder;
                }
                recorder.release();
            }
        }
        throw new IOException("không mở được micro");
    }

    private static void enableEffects(int sessionId, List<AudioEffect> out) {
        // Chỉ bật lọc ồn; không bật AcousticEchoCanceler vì một số máy chuyển định tuyến sang loa trong.
        try {
            if (NoiseSuppressor.isAvailable()) {
                NoiseSuppressor ns = NoiseSuppressor.create(sessionId);
                if (ns != null) {
                    ns.setEnabled(true);
                    out.add(ns);
                }
            }
        } catch (Exception ignored) {
        }
    }

    // -------------------------------------------------------------------- loa

    private void speakerLoop(String host, int port) {
        final int chunkBytes = SPEAKER_SAMPLE_RATE / 100 * 2;          // 10 ms
        final int maxBacklogBytes = SPEAKER_SAMPLE_RATE * 2 * 15 / 100; // 150 ms
        while (running) {
            AudioTrack track = null;
            Socket socket = null;
            try {
                socket = connect(host, port, 'S', SPEAKER_SAMPLE_RATE);
                speakerSocket = socket;
                DataInputStream in = new DataInputStream(
                        new BufferedInputStream(socket.getInputStream(), 32768));
                ensureMediaRouting();
                track = createTrack();
                track.play();
                setSpeaker(STATE_CONNECTED, "Đã kết nối, " + (SPEAKER_SAMPLE_RATE / 1000) + " kHz");
                byte[] buffer = new byte[chunkBytes];
                while (running) {
                    in.readFully(buffer);
                    // Nếu dữ liệu dồn ứ (mạng giật hoặc lệch xung nhịp), bỏ bớt để giữ độ trễ thấp.
                    if (in.available() > maxBacklogBytes) {
                        continue;
                    }
                    track.write(buffer, 0, buffer.length);
                }
            } catch (EOFException e) {
                if (running) {
                    setSpeaker(STATE_ERROR, "Máy tính đã ngắt, đang thử lại");
                }
            } catch (Exception e) {
                if (running) {
                    setSpeaker(STATE_ERROR, shortMessage(e));
                }
            } finally {
                closeQuietly(socket);
                speakerSocket = null;
                if (track != null) {
                    try {
                        track.stop();
                    } catch (Exception ignored) {
                    }
                    track.release();
                }
            }
            sleepWhileRunning(1500);
        }
    }

    private static AudioTrack createTrack() {
        int min = AudioTrack.getMinBufferSize(SPEAKER_SAMPLE_RATE, AudioFormat.CHANNEL_OUT_MONO,
                AudioFormat.ENCODING_PCM_16BIT);
        AudioTrack.Builder builder = new AudioTrack.Builder()
                .setAudioAttributes(new AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_MEDIA)
                        .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)
                        .build())
                .setAudioFormat(new AudioFormat.Builder()
                        .setSampleRate(SPEAKER_SAMPLE_RATE)
                        .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                        .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                        .build())
                .setBufferSizeInBytes(Math.max(min, SPEAKER_SAMPLE_RATE * 2 * 6 / 100))
                .setTransferMode(AudioTrack.MODE_STREAM);
        if (Build.VERSION.SDK_INT >= 26) {
            builder.setPerformanceMode(AudioTrack.PERFORMANCE_MODE_LOW_LATENCY);
        }
        return builder.build();
    }

    // ---------------------------------------------------------------- tiện ích

    private static Socket connect(String host, int port, char kind, int rate) throws IOException {
        Socket socket = new Socket();
        try {
            socket.setTcpNoDelay(true);
            socket.connect(new InetSocketAddress(host, port), 3000);
            DataOutputStream out = new DataOutputStream(socket.getOutputStream());
            out.write(MAGIC);
            out.writeByte(kind);
            out.writeInt(rate);
            out.flush();
            return socket;
        } catch (IOException e) {
            closeQuietly(socket);
            throw e;
        }
    }

    private void startInForeground(boolean mic, boolean speaker) {
        NotificationManager nm = getSystemService(NotificationManager.class);
        if (Build.VERSION.SDK_INT >= 26 && nm != null) {
            NotificationChannel channel = new NotificationChannel(CHANNEL_ID,
                    "Phone Audio Bridge", NotificationManager.IMPORTANCE_LOW);
            nm.createNotificationChannel(channel);
        }
        PendingIntent openApp = PendingIntent.getActivity(this, 0,
                new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);

        String text;
        if (mic && speaker) {
            text = "Đang làm micro + loa cho máy tính";
        } else if (mic) {
            text = "Đang làm micro cho máy tính";
        } else {
            text = "Đang làm loa cho máy tính";
        }

        Notification.Builder builder = Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(this, CHANNEL_ID)
                : new Notification.Builder(this);
        Notification notification = builder
                .setContentTitle("Phone Audio Bridge")
                .setContentText(text)
                .setSmallIcon(android.R.drawable.ic_btn_speak_now)
                .setContentIntent(openApp)
                .setOngoing(true)
                .build();

        if (Build.VERSION.SDK_INT >= 29) {
            int type = 0;
            if (mic && Build.VERSION.SDK_INT >= 30) {
                type |= ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE;
            }
            if (speaker || type == 0) {
                type |= ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK;
            }
            startForeground(NOTIFICATION_ID, notification, type);
        } else {
            startForeground(NOTIFICATION_ID, notification);
        }
    }

    /** Giữ chế độ âm thanh media bình thường để loa ngoài phát đúng âm lượng, không bị chuyển sang loa trong. */
    private void ensureMediaRouting() {
        try {
            AudioManager am = getSystemService(AudioManager.class);
            if (am == null) {
                return;
            }
            if (am.getMode() != AudioManager.MODE_NORMAL) {
                am.setMode(AudioManager.MODE_NORMAL);
            }
            if (Build.VERSION.SDK_INT >= 31) {
                am.clearCommunicationDevice();
            }
        } catch (Exception ignored) {
        }
    }

    private void acquireLocks() {
        try {
            PowerManager pm = getSystemService(PowerManager.class);
            if (pm != null) {
                wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "PhoneAudioBridge:audio");
                wakeLock.acquire();
            }
        } catch (Exception ignored) {
        }
        try {
            WifiManager wm = (WifiManager) getApplicationContext().getSystemService(Context.WIFI_SERVICE);
            if (wm != null) {
                int mode = Build.VERSION.SDK_INT >= 29
                        ? WifiManager.WIFI_MODE_FULL_LOW_LATENCY
                        : WifiManager.WIFI_MODE_FULL_HIGH_PERF;
                wifiLock = wm.createWifiLock(mode, "PhoneAudioBridge:wifi");
                wifiLock.acquire();
            }
        } catch (Exception ignored) {
        }
    }

    private void releaseLocks() {
        try {
            if (wakeLock != null && wakeLock.isHeld()) {
                wakeLock.release();
            }
        } catch (Exception ignored) {
        }
        try {
            if (wifiLock != null && wifiLock.isHeld()) {
                wifiLock.release();
            }
        } catch (Exception ignored) {
        }
        wakeLock = null;
        wifiLock = null;
    }

    private static void sleepWhileRunning(long ms) {
        long end = System.currentTimeMillis() + ms;
        while (running && System.currentTimeMillis() < end) {
            try {
                Thread.sleep(100);
            } catch (InterruptedException e) {
                return;
            }
        }
    }

    private static void closeQuietly(Socket socket) {
        if (socket != null) {
            try {
                socket.close();
            } catch (Exception ignored) {
            }
        }
    }

    private static void joinQuietly(Thread thread) {
        if (thread != null) {
            try {
                thread.join(1000);
            } catch (InterruptedException ignored) {
            }
        }
    }

    private static String shortMessage(Exception e) {
        String msg = e.getMessage();
        if (msg == null || msg.isEmpty()) {
            msg = e.getClass().getSimpleName();
        }
        if (msg.contains("ECONNREFUSED")) {
            return "Chờ máy tính: hãy mở chương trình trên máy tính";
        }
        if (msg.contains("ETIMEDOUT") || msg.contains("timed out") || msg.contains("EHOSTUNREACH")
                || msg.contains("ENETUNREACH")) {
            return "Không tới được máy tính: kiểm tra Wi-Fi và IP";
        }
        if (msg.contains("không mở được micro")) {
            return "Không mở được micro: ứng dụng khác đang dùng";
        }
        return "Đang thử lại: " + (msg.length() > 50 ? msg.substring(0, 50) + "…" : msg);
    }
}
