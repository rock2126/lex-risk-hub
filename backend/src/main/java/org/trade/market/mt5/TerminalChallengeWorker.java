package org.trade.market.mt5;

import java.io.*;
import java.nio.file.*;
import java.util.concurrent.TimeUnit;

/** Local Portexa compute worker protocol. No network service is used. */
public final class TerminalChallengeWorker implements ChallengeSolver {
    private final String executable, image;
    public TerminalChallengeWorker(String executable, String image) {
        this.executable=executable; this.image=image;
    }
    public static TerminalChallengeWorker fromEnvironment() {
        Path directory = Path.of(System.getProperty("mt5.worker.dir", defaultDirectory().toString()));
        return configured(System.getenv("MT5_COMPUTE_WORKER"), System.getenv("MT5_TERMINAL_IMAGE"), directory);
    }
    private static Path defaultDirectory() {
        Path repositoryPath = Path.of("trade-quote-adapter", "trade-quote-mt5", "native", "mt5-worker");
        return Files.isDirectory(repositoryPath) ? repositoryPath : Path.of("native", "mt5-worker");
    }
    static TerminalChallengeWorker configured(String executable, String image, Path directory) {
        Path absolute = directory.toAbsolutePath().normalize();
        return new TerminalChallengeWorker(
            executable == null || executable.isBlank() ? absolute.resolve("compute").toString() : executable,
            image == null || image.isBlank() ? absolute.resolve("terminal-image").toString() : image);
    }
    @Override public long compute(byte[] challenge) throws IOException {
        if (challenge.length<24 || challenge.length>4096 || challenge.length%8!=0)
            throw new IOException("Unsupported MT5 extension 28 size");
        if (executable==null || image==null || !Files.isExecutable(Path.of(executable)) || !Files.isRegularFile(Path.of(image)))
            throw new IOException("Configure MT5_COMPUTE_WORKER and MT5_TERMINAL_IMAGE for extension 28");
        Process process=new ProcessBuilder(executable,image).redirectError(ProcessBuilder.Redirect.DISCARD).start();
        // The worker writes its 4-byte ready marker before consuming input. Output is only 12 bytes.
        try {
            try(OutputStream stdin=process.getOutputStream()) {
                stdin.write(NativeAuth.le(new byte[4]).putInt(challenge.length/8).array());
                stdin.write(challenge);
            }
            if (!process.waitFor(10,TimeUnit.SECONDS)) throw new IOException("MT5 challenge worker timed out");
            if (process.exitValue()!=0) throw new IOException("MT5 challenge worker failed: exit="+process.exitValue());
            byte[] reply=NativeAuth.readFully(process.getInputStream(),12);
            if (NativeAuth.le(reply).getInt()!=1) throw new IOException("Invalid MT5 challenge worker ready marker");
            return NativeAuth.le(reply).getLong(4);
        } catch(InterruptedException ex) {
            Thread.currentThread().interrupt(); throw new IOException("MT5 challenge worker interrupted",ex);
        } finally { process.destroyForcibly(); }
    }
}
