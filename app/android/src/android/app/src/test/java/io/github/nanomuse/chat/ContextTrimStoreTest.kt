package io.github.nanomuse.chat

import io.github.nanomuse.cloud.CloudExecClient
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Slice 1.8: spills live on the server, so these tests fake the server
 * file operations in memory and verify the same guarantees the old
 * on-phone store had: recoverable payloads, hash-verified reuse,
 * corruption replacement, no cross-payload overwrite, failure returns
 * no reference, and caller names cannot escape the offload directory.
 */
class ContextTrimStoreTest {

    /** In-memory stand-in for the session's server workspace. */
    private class FakeServer {
        val files = LinkedHashMap<String, ByteArray>()
        var writeCalls = 0
        var failWrites = false

        fun store(): ContextTrimStore = ContextTrimStore(
            sessionId = "test-session",
            statFn = { path ->
                files[path]?.let {
                    CloudExecClient.StatOutcome(exists = true, isDir = false, size = it.size.toLong(), modifiedMs = 0L)
                } ?: CloudExecClient.StatOutcome(exists = false, isDir = false, size = 0L, modifiedMs = 0L)
            },
            readFn = { path -> files[path] },
            writeFn = { path, bytes ->
                if (failWrites) throw IllegalStateException("server unavailable")
                writeCalls++
                files[path] = bytes
            },
        )

        fun text(path: String): String = String(files.getValue(path), Charsets.UTF_8)
    }

    private fun spill(content: String, kind: ContextTrimming.Kind = ContextTrimming.Kind.RESULT) =
        ContextTrimming.Spill("untrusted-key", "tool-id", "file_read", content, kind)

    @Test
    fun `full UTF8 payload is recoverable through a sandbox path`() {
        val server = FakeServer()
        val original = "原始结果和 emoji 🐈\n".repeat(2_000)
        val path = server.store().write(spill(original))
        assertNotNull(path)
        assertTrue(path!!.startsWith(ContextTrimStore.LINUX_BASE + "/"))
        assertFalse(path.contains("test-session"))
        assertEquals(original, server.text(path))
        assertEquals(1, server.files.size)
    }

    @Test
    fun `same content reuses its verified file without rewriting`() {
        val server = FakeServer()
        val store = server.store()
        val original = spill("already saved".repeat(500))
        val path = store.write(original)!!
        val reused = store.write(original.copy(key = "another key", toolId = "another id"))
        assertEquals(path, reused)
        assertEquals(1, server.writeCalls)
        assertEquals(1, server.files.size)
    }

    @Test
    fun `equal length corruption is detected by hash and replaced with complete original`() {
        val server = FakeServer()
        val store = server.store()
        val original = spill("abc".repeat(2_000))
        val path = store.write(original)!!
        server.files[path] = "xyz".repeat(2_000).toByteArray(Charsets.UTF_8)
        assertEquals(path, store.write(original))
        assertEquals(original.content, server.text(path))
        assertEquals(1, server.files.size)
    }

    @Test
    fun `different payloads cannot overwrite each other despite repeated tool ids`() {
        val server = FakeServer()
        val store = server.store()
        val first = store.write(spill("first evidence"))!!
        val second = store.write(spill("second evidence"))!!
        assertNotEquals(first, second)
        assertEquals("first evidence", server.text(first))
        assertEquals("second evidence", server.text(second))
    }

    @Test
    fun `failed publication returns no reference and stores nothing`() {
        val server = FakeServer()
        server.failWrites = true
        assertNull(server.store().write(spill("payload")))
        assertTrue(server.files.isEmpty())

        // A later successful write still publishes completely.
        server.failWrites = false
        val path = server.store().write(spill("publication must be complete"))
        assertNotNull(path)
        assertEquals("publication must be complete", server.text(path!!))
    }

    @Test
    fun `caller names cannot escape the offload directory`() {
        val server = FakeServer()
        val input = spill("{\"content\":\"original\"}", ContextTrimming.Kind.ARGUMENTS).copy(
            key = "../../elsewhere", toolId = "../escape", toolName = "/outside",
        )
        val path = server.store().write(input)!!
        assertFalse(path.contains(".."))
        assertTrue(path.endsWith(".json"))
        assertEquals(input.content, server.text(path))
        assertEquals(1, server.files.size)
    }
}
