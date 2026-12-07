package org.trade.market.mt5;

import java.io.IOException;
import java.nio.file.*;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import static org.junit.jupiter.api.Assertions.*;

class TerminalChallengeWorkerTest {
    @TempDir Path directory;
    private TerminalChallengeWorker worker(String script) throws IOException {
        Path executable=directory.resolve("compute"), image=directory.resolve("terminal-image");
        Files.writeString(executable,"#!/bin/sh\n"+script+"\n");
        assertTrue(executable.toFile().setExecutable(true));
        Files.write(image,new byte[0]);
        return new TerminalChallengeWorker(executable.toString(),image.toString());
    }
    @Test void passesWordCountAndChallengeAndReadsRawResult() throws Exception {
        TerminalChallengeWorker worker=worker("cat > '"+directory.resolve("input")+"'\nprintf '\\001\\000\\000\\000\\052\\000\\000\\000\\000\\000\\000\\000'");
        byte[] challenge=new byte[24]; challenge[0]=7;
        assertEquals(42,worker.compute(challenge));
        byte[] request=Files.readAllBytes(directory.resolve("input"));
        assertEquals(3,NativeAuth.le(request).getInt());
        assertEquals(28,request.length); assertEquals(7,request[4]);
    }
    @Test void rejectsMissingConfigurationAndInvalidChallenge() {
        TerminalChallengeWorker worker=new TerminalChallengeWorker(null,null);
        assertThrows(IOException.class,()->worker.compute(new byte[24]));
        assertThrows(IOException.class,()->worker.compute(new byte[23]));
    }
    @Test void rejectsShortOrFailedWorkerResponses() throws Exception {
        TerminalChallengeWorker shortReply=worker("cat > /dev/null\nprintf '\\001'");
        assertThrows(IOException.class,()->shortReply.compute(new byte[24]));
        TerminalChallengeWorker failed=worker("exit 2");
        assertThrows(IOException.class,()->failed.compute(new byte[24]));
    }
}
