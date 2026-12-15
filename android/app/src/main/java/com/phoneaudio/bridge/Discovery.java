package com.phoneaudio.bridge;

import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.net.SocketTimeoutException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;

/** Tìm máy tính đang chạy PhoneAudioBridge trong cùng mạng bằng UDP broadcast. */
final class Discovery {

    static final class Found {
        final String ip;
        final String name;

        Found(String ip, String name) {
            this.ip = ip;
            this.name = name;
        }
    }

    private Discovery() {
    }

    /** Chạy trên luồng nền. Mất khoảng {@code durationMs} mili-giây. */
    static List<Found> search(int durationMs) {
        List<Found> found = new ArrayList<>();
        byte[] query = "PAB1?".getBytes(StandardCharsets.US_ASCII);
        try (DatagramSocket socket = new DatagramSocket()) {
            socket.setBroadcast(true);
            socket.setSoTimeout(300);
            Set<InetAddress> targets = broadcastTargets();
            byte[] buf = new byte[512];
            long end = System.currentTimeMillis() + durationMs;
            long nextSend = 0;
            while (System.currentTimeMillis() < end) {
                long now = System.currentTimeMillis();
                if (now >= nextSend) {
                    for (InetAddress target : targets) {
                        try {
                            socket.send(new DatagramPacket(query, query.length, target,
                                    AudioService.DISCOVERY_PORT));
                        } catch (Exception ignored) {
                        }
                    }
                    nextSend = now + 500;
                }
                DatagramPacket packet = new DatagramPacket(buf, buf.length);
                try {
                    socket.receive(packet);
                } catch (SocketTimeoutException e) {
                    continue;
                }
                String msg = new String(packet.getData(), 0, packet.getLength(), StandardCharsets.UTF_8);
                if (!msg.startsWith("PAB1!")) {
                    continue;
                }
                String ip = packet.getAddress().getHostAddress();
                String name = msg.substring(5).trim();
                boolean duplicate = false;
                for (Found f : found) {
                    if (f.ip.equals(ip)) {
                        duplicate = true;
                        break;
                    }
                }
                if (!duplicate) {
                    found.add(new Found(ip, name.isEmpty() ? ip : name));
                }
            }
        } catch (Exception ignored) {
        }
        return found;
    }

    private static Set<InetAddress> broadcastTargets() {
        Set<InetAddress> targets = new LinkedHashSet<>();
        try {
            for (NetworkInterface ni : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                if (!ni.isUp() || ni.isLoopback()) {
                    continue;
                }
                for (InterfaceAddress ia : ni.getInterfaceAddresses()) {
                    if (ia.getBroadcast() != null) {
                        targets.add(ia.getBroadcast());
                    }
                }
            }
        } catch (Exception ignored) {
        }
        try {
            targets.add(InetAddress.getByName("255.255.255.255"));
        } catch (Exception ignored) {
        }
        return targets;
    }
}
