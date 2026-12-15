package com.phoneaudio.bridge;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.drawable.Drawable;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.List;

/** Màn hình chính. Toàn bộ kiểu dáng lấy từ {@link Ui} (token chung với bản web). */
public class MainActivity extends Activity {

    private static final int REQUEST_PERMISSIONS = 1;
    private static final String PREFS = "settings";
    private static final String MODE_USB = "usb";
    private static final String MODE_WIFI = "wifi";

    private Ui ui;
    private String mode = MODE_WIFI;
    private boolean discovering = false;
    private boolean micOn = true;
    private boolean speakerOn = true;

    private View segIndicator;
    private TextView segWifi;
    private TextView segUsb;
    private View wifiPanel;
    private View usbPanel;
    private EditText ipInput;
    private TextView findButton;
    private LinearLayout foundList;
    private TextView micChip;
    private TextView speakerChip;
    private TextView mainButton;
    private TextView micStatus;
    private TextView speakerStatus;
    private TextView toast;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable hideToast = () -> toast.animate().alpha(0f).translationY(ui.dp(12))
            .setDuration(Ui.T_BASE).setInterpolator(Ui.easeApple()).start();
    private final Runnable refresher = new Runnable() {
        @Override
        public void run() {
            refreshUi();
            handler.postDelayed(this, 150);
        }
    };

    // ================================================================ dựng màn hình

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        ui = new Ui(this);
        Window window = getWindow();
        window.setStatusBarColor(Ui.BG);
        window.setNavigationBarColor(Ui.BG);
        window.getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR);

        LinearLayout content = new LinearLayout(this);
        content.setOrientation(LinearLayout.VERTICAL);
        content.setPadding(ui.dp(16), ui.dp(20), ui.dp(16), ui.dp(24));
        content.addView(buildHeader());
        content.addView(buildConnectionCard());
        content.addView(buildRoleCard());
        content.addView(buildMainButton());
        content.addView(buildStatusCard());
        TextView note = ui.text("Nếu người nghe bị vọng tiếng khi dùng cả micro và loa, hãy cắm tai nghe "
                + "vào điện thoại hoặc giảm âm lượng loa.", Ui.FS_SMALL, Ui.TEXT_2, false);
        note.setPadding(ui.dp(2), ui.dp(4), ui.dp(2), 0);
        content.addView(note);

        ScrollView scroll = new ScrollView(this);
        scroll.setVerticalScrollBarEnabled(false);
        scroll.setOverScrollMode(View.OVER_SCROLL_NEVER);
        scroll.addView(content);

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Ui.BG);
        root.setFitsSystemWindows(true);
        root.addView(scroll);
        root.addView(buildToast());
        setContentView(root);

        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        mode = prefs.getString("mode", MODE_WIFI);
        ipInput.setText(prefs.getString("wifi_host", ""));
        micOn = prefs.getBoolean("mic", true);
        speakerOn = prefs.getBoolean("speaker", true);
        applyMode(false);
        applyChips();
        refreshUi();
    }

    private View buildHeader() {
        LinearLayout row = new LinearLayout(this);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(0, 0, 0, ui.dp(18));
        ImageView icon = new ImageView(this);
        Drawable appIcon = getApplicationInfo().loadIcon(getPackageManager());
        icon.setImageDrawable(appIcon);
        row.addView(icon, new LinearLayout.LayoutParams(ui.dp(40), ui.dp(40)));
        LinearLayout col = new LinearLayout(this);
        col.setOrientation(LinearLayout.VERTICAL);
        col.setPadding(ui.dp(Ui.GAP), 0, 0, 0);
        col.addView(ui.text("Phone Audio Bridge", Ui.FS_TITLE, Ui.TEXT, true));
        col.addView(ui.text("Micro và loa không dây cho máy tính", Ui.FS_SMALL, Ui.TEXT_2, false));
        row.addView(col);
        return row;
    }

    private View buildConnectionCard() {
        LinearLayout card = card("Kết nối");

        // Nhóm tab có chỉ báo trượt (luật C4): nền brand-soft trượt 180 ms, không nảy.
        FrameLayout seg = new FrameLayout(this);
        seg.setBackground(ui.shape(Ui.SURFACE_SOFT, Ui.R_CTRL, Ui.BORDER));
        segIndicator = new View(this);
        segIndicator.setBackground(ui.shape(Ui.BRAND_SOFT, Ui.R_CTRL, 0));
        seg.addView(segIndicator, new FrameLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT));
        LinearLayout labels = new LinearLayout(this);
        segWifi = segLabel("Wi-Fi");
        segUsb = segLabel("USB");
        segWifi.setOnClickListener(v -> setMode(MODE_WIFI));
        segUsb.setOnClickListener(v -> setMode(MODE_USB));
        labels.addView(segWifi, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 1));
        labels.addView(segUsb, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 1));
        seg.addView(labels, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT));
        seg.addOnLayoutChangeListener((v, l, t, r, b, ol, ot, or, ob) -> {
            ViewGroup.LayoutParams lp = segIndicator.getLayoutParams();
            int half = (r - l) / 2;
            if (lp.width != half) {
                lp.width = half;
                segIndicator.setLayoutParams(lp);
                segIndicator.setTranslationX(MODE_WIFI.equals(mode) ? 0 : half);
            }
        });
        card.addView(seg, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ui.dp(Ui.H_CTRL)));

        // Wi-Fi
        LinearLayout wifi = new LinearLayout(this);
        wifi.setOrientation(LinearLayout.VERTICAL);
        wifi.setPadding(0, ui.dp(Ui.GAP), 0, 0);
        LinearLayout ipRow = new LinearLayout(this);
        ipRow.setGravity(Gravity.CENTER_VERTICAL);
        ipInput = new EditText(this);
        ipInput.setHint("Địa chỉ IP máy tính");
        ipInput.setSingleLine(true);
        ipInput.setTextSize(TypedValue.COMPLEX_UNIT_SP, Ui.FS_BODY + 2);
        ipInput.setTextColor(Ui.TEXT);
        ipInput.setHintTextColor(Ui.MUTED);
        ipInput.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        ipInput.setPadding(ui.dp(12), 0, ui.dp(12), 0);
        ipInput.setBackground(ui.shape(Ui.SURFACE, Ui.R_CTRL, Ui.BORDER));
        ipRow.addView(ipInput, new LinearLayout.LayoutParams(0, ui.dp(Ui.H_CTRL), 1));
        findButton = ui.ctl("Tìm", Icon.SEARCH, false);
        findButton.setOnClickListener(v -> discover(false));
        LinearLayout.LayoutParams fp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ui.dp(Ui.H_CTRL));
        fp.leftMargin = ui.dp(8);
        ipRow.addView(findButton, fp);
        wifi.addView(ipRow);
        foundList = new LinearLayout(this);
        foundList.setOrientation(LinearLayout.VERTICAL);
        wifi.addView(foundList);
        TextView hint = ui.text("Điện thoại và máy tính dùng chung Wi-Fi. Bấm Tìm để tự dò máy tính.",
                Ui.FS_SMALL, Ui.TEXT_2, false);
        hint.setPadding(0, ui.dp(8), 0, 0);
        wifi.addView(hint);
        wifiPanel = wifi;
        card.addView(wifi);

        // USB
        TextView usb = ui.text("1. Bật Gỡ lỗi USB trong Tùy chọn nhà phát triển.\n"
                + "2. Cắm cáp vào máy tính, chọn Cho phép khi điện thoại hỏi.\n"
                + "3. Trên máy tính mở PhoneAudioBridge và chọn Android USB.", Ui.FS_BODY, Ui.TEXT_2, false);
        usb.setLineSpacing(ui.dp(3), 1f);
        usb.setPadding(0, ui.dp(Ui.GAP), 0, 0);
        usbPanel = usb;
        card.addView(usb);
        return card;
    }

    private View buildRoleCard() {
        LinearLayout card = card("Dùng điện thoại làm");
        LinearLayout row = new LinearLayout(this);
        micChip = ui.ctl("Micro", Icon.MIC, false);
        speakerChip = ui.ctl("Loa", Icon.SPEAKER, false);
        micChip.setOnClickListener(v -> {
            micOn = !micOn;
            applyChips();
        });
        speakerChip.setOnClickListener(v -> {
            speakerOn = !speakerOn;
            applyChips();
        });
        LinearLayout.LayoutParams a = new LinearLayout.LayoutParams(0, ui.dp(Ui.H_CTRL), 1);
        LinearLayout.LayoutParams b = new LinearLayout.LayoutParams(0, ui.dp(Ui.H_CTRL), 1);
        b.leftMargin = ui.dp(8);
        row.addView(micChip, a);
        row.addView(speakerChip, b);
        card.addView(row);
        return card;
    }

    private View buildMainButton() {
        mainButton = ui.ctl("Bắt đầu", Icon.PLAY, true);
        mainButton.setOnClickListener(v -> onMainButton());
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ui.dp(Ui.H_CTRL));
        lp.bottomMargin = ui.dp(Ui.GAP);
        mainButton.setLayoutParams(lp);
        return mainButton;
    }

    private View buildStatusCard() {
        LinearLayout card = card("Trạng thái");
        micStatus = ui.text("", Ui.FS_BODY, Ui.TEXT_2, false);
        speakerStatus = ui.text("", Ui.FS_BODY, Ui.TEXT_2, false);
        card.addView(statusRow("Micro", micStatus));
        View gap = new View(this);
        card.addView(gap, new LinearLayout.LayoutParams(1, ui.dp(6)));
        card.addView(statusRow("Loa", speakerStatus));
        return card;
    }

    private View buildToast() {
        toast = ui.text("", Ui.FS_BODY, 0xFFFFFFFF, false);
        toast.setBackground(ui.shape(Ui.TEXT, Ui.R_CTRL, 0));
        toast.setPadding(ui.dp(14), ui.dp(8), ui.dp(14), ui.dp(8));
        toast.setAlpha(0f);
        toast.setTranslationY(ui.dp(12));
        FrameLayout.LayoutParams lp = new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL);
        lp.bottomMargin = ui.dp(24);
        lp.leftMargin = ui.dp(16);
        lp.rightMargin = ui.dp(16);
        toast.setLayoutParams(lp);
        return toast;
    }

    // ===================================================================== hành vi

    private void showToast(String msg) {
        toast.setText(msg);
        handler.removeCallbacks(hideToast);
        toast.animate().alpha(1f).translationY(0).setDuration(Ui.T_BASE).setInterpolator(Ui.easeApple()).start();
        handler.postDelayed(hideToast, 2600);
    }

    private void setMode(String newMode) {
        if (AudioService.isRunning() || discovering || newMode.equals(mode)) {
            return;
        }
        mode = newMode;
        getSharedPreferences(PREFS, MODE_PRIVATE).edit().putString("mode", mode).apply();
        applyMode(true);
        if (MODE_WIFI.equals(mode) && ipInput.getText().toString().trim().isEmpty()) {
            discover(false);
        }
    }

    private void applyMode(boolean animate) {
        boolean wifi = MODE_WIFI.equals(mode);
        segWifi.setTextColor(wifi ? Ui.BRAND : Ui.TEXT_2);
        segUsb.setTextColor(wifi ? Ui.TEXT_2 : Ui.BRAND);
        int target = wifi ? 0 : segIndicator.getLayoutParams().width;
        if (animate) {
            segIndicator.animate().translationX(target).setDuration(Ui.T_BASE)
                    .setInterpolator(Ui.easeApple()).start();
        } else {
            segIndicator.setTranslationX(target);
        }
        wifiPanel.setVisibility(wifi ? View.VISIBLE : View.GONE);
        usbPanel.setVisibility(wifi ? View.GONE : View.VISIBLE);
    }

    private void applyChips() {
        ui.styleChip(micChip, Icon.MIC, micOn);
        ui.styleChip(speakerChip, Icon.SPEAKER, speakerOn);
    }

    private void discover(boolean startAfter) {
        if (discovering) {
            return;
        }
        discovering = true;
        foundList.removeAllViews();
        refreshUi();
        new Thread(() -> {
            List<Discovery.Found> found = Discovery.search(2000);
            runOnUiThread(() -> {
                discovering = false;
                onDiscovered(found, startAfter);
                refreshUi();
            });
        }, "discovery").start();
    }

    private void onDiscovered(List<Discovery.Found> found, boolean startAfter) {
        if (isFinishing()) {
            return;
        }
        if (found.isEmpty()) {
            showToast("Chưa thấy máy tính. Hãy mở chương trình trên máy tính.");
            return;
        }
        if (found.size() == 1) {
            useHost(found.get(0), startAfter);
            return;
        }
        // Nhiều máy tính: hiện danh sách để chọn ngay trong thẻ, không dùng hộp thoại hệ thống.
        for (Discovery.Found f : found) {
            TextView row = ui.ctl(f.name + "   " + f.ip, -1, false);
            row.setGravity(Gravity.CENTER_VERTICAL | Gravity.START);
            row.setOnClickListener(v -> {
                foundList.removeAllViews();
                useHost(f, startAfter);
            });
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ui.dp(Ui.H_CTRL));
            lp.topMargin = ui.dp(8);
            foundList.addView(row, lp);
        }
    }

    private void useHost(Discovery.Found host, boolean startAfter) {
        ipInput.setText(host.ip);
        showToast("Đã chọn " + host.name);
        if (startAfter) {
            onMainButton();
        }
    }

    private void onMainButton() {
        if (AudioService.isRunning()) {
            stopService(new Intent(this, AudioService.class));
            return;
        }
        if (!micOn && !speakerOn) {
            showToast("Hãy chọn Micro hoặc Loa");
            return;
        }
        if (MODE_WIFI.equals(mode) && ipInput.getText().toString().trim().isEmpty()) {
            discover(true);
            return;
        }
        getSharedPreferences(PREFS, MODE_PRIVATE).edit()
                .putString("mode", mode)
                .putString("wifi_host", ipInput.getText().toString().trim())
                .putBoolean("mic", micOn)
                .putBoolean("speaker", speakerOn)
                .apply();

        List<String> needed = new ArrayList<>();
        if (micOn && !granted(Manifest.permission.RECORD_AUDIO)) {
            needed.add(Manifest.permission.RECORD_AUDIO);
        }
        if (Build.VERSION.SDK_INT >= 33 && !granted(Manifest.permission.POST_NOTIFICATIONS)) {
            needed.add(Manifest.permission.POST_NOTIFICATIONS);
        }
        if (needed.isEmpty()) {
            startBridge();
        } else {
            requestPermissions(needed.toArray(new String[0]), REQUEST_PERMISSIONS);
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode != REQUEST_PERMISSIONS) {
            return;
        }
        if (micOn && !granted(Manifest.permission.RECORD_AUDIO)) {
            showToast("Cần quyền micro để dùng điện thoại làm micro");
            if (!speakerOn) {
                return;
            }
        }
        startBridge();
    }

    private void startBridge() {
        String host = MODE_USB.equals(mode) ? "127.0.0.1" : ipInput.getText().toString().trim();
        Intent intent = new Intent(this, AudioService.class)
                .putExtra(AudioService.EXTRA_HOST, host)
                .putExtra(AudioService.EXTRA_PORT, AudioService.PORT)
                .putExtra(AudioService.EXTRA_MIC, micOn)
                .putExtra(AudioService.EXTRA_SPEAKER, speakerOn);
        try {
            if (Build.VERSION.SDK_INT >= 26) {
                startForegroundService(intent);
            } else {
                startService(intent);
            }
        } catch (Exception e) {
            showToast("Không khởi động được, hãy thử lại");
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        handler.post(refresher);
    }

    @Override
    protected void onPause() {
        super.onPause();
        handler.removeCallbacks(refresher);
    }

    private void refreshUi() {
        boolean running = AudioService.isRunning();
        mainButton.setText(running ? "Dừng" : (discovering ? "Đang tìm máy tính" : "Bắt đầu"));
        ui.setIcon(mainButton, running ? Icon.STOP : Icon.PLAY, 0xFFFFFFFF);
        mainButton.setEnabled(!discovering);
        mainButton.setAlpha(discovering ? 0.7f : 1f);

        boolean editable = !running && !discovering;
        float dim = editable ? 1f : 0.55f;
        for (View v : new View[]{segWifi, segUsb, ipInput, findButton, micChip, speakerChip}) {
            v.setEnabled(editable);
            v.setAlpha(dim);
        }
        findButton.setText(discovering ? "Đang tìm" : "Tìm");

        if (!running) {
            showState(micStatus, AudioService.STATE_OFF, micOn ? "Sẵn sàng" : "Tắt");
            showState(speakerStatus, AudioService.STATE_OFF, speakerOn ? "Sẵn sàng" : "Tắt");
            return;
        }
        int ms = AudioService.micState();
        String micText = AudioService.micStatus();
        if (ms == AudioService.STATE_CONNECTED && AudioService.micLevel() > 0.06f) {
            micText = "Đang thu tiếng";
        }
        showState(micStatus, ms, micText);
        showState(speakerStatus, AudioService.speakerState(), AudioService.speakerStatus());
    }

    /** Trạng thái là chữ có màu, không dùng chấm (luật A2). */
    private void showState(TextView label, int state, String text) {
        int color;
        switch (state) {
            case AudioService.STATE_CONNECTED:
                color = Ui.ST_OK;
                break;
            case AudioService.STATE_CONNECTING:
                color = Ui.ST_WAIT;
                break;
            case AudioService.STATE_ERROR:
                color = Ui.ST_ERR;
                break;
            default:
                color = Ui.TEXT_2;
        }
        label.setTextColor(color);
        label.setText(text);
    }

    private boolean granted(String permission) {
        return checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED;
    }

    // ============================================================ thành phần kit

    private LinearLayout card(String title) {
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(ui.dp(Ui.PAD_CARD), ui.dp(14), ui.dp(Ui.PAD_CARD), ui.dp(Ui.PAD_CARD));
        card.setBackground(ui.shape(Ui.SURFACE, Ui.R_CARD, Ui.BORDER));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.bottomMargin = ui.dp(Ui.GAP);
        card.setLayoutParams(lp);
        TextView h = ui.text(title, Ui.FS_SMALL, Ui.TEXT_2, true);
        h.setPadding(0, 0, 0, ui.dp(10));
        card.addView(h);
        return card;
    }

    private TextView segLabel(String text) {
        TextView t = ui.text(text, Ui.FS_BODY + 1, Ui.TEXT_2, true);
        t.setGravity(Gravity.CENTER);
        t.setClickable(true);
        return t;
    }

    private View statusRow(String name, TextView status) {
        LinearLayout row = new LinearLayout(this);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.addView(ui.text(name, Ui.FS_BODY + 1, Ui.TEXT, true),
                new LinearLayout.LayoutParams(ui.dp(60), ViewGroup.LayoutParams.WRAP_CONTENT));
        row.addView(status, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        return row;
    }
}
