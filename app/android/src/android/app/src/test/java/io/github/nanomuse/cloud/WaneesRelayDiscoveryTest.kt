package io.github.nanomuse.cloud

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** Wanees: the pointer file's one address, held to the typed-address rules. */
class WaneesRelayDiscoveryTest {

    @Test
    fun `the pointer line is the relay address`() {
        assertEquals(
            "https://example-tunnel.invalid",
            WaneesRelayDiscovery.parsePointer("https://example-tunnel.invalid\n"),
        )
    }

    @Test
    fun `blank lines before the address are skipped`() {
        assertEquals(
            "https://relay.example.org:8790",
            WaneesRelayDiscovery.parsePointer("\n\n  https://relay.example.org:8790/  \n"),
        )
    }

    @Test
    fun `only the first address line counts`() {
        assertEquals(
            "https://first.example.org",
            WaneesRelayDiscovery.parsePointer("https://first.example.org\nhttps://second.example.org\n"),
        )
    }

    @Test
    fun `an empty pointer names nothing`() {
        assertNull(WaneesRelayDiscovery.parsePointer(""))
        assertNull(WaneesRelayDiscovery.parsePointer("  \n\n"))
    }

    @Test
    fun `plain http to a public host is refused`() {
        assertNull(WaneesRelayDiscovery.parsePointer("http://relay.example.org"))
    }

    @Test
    fun `text without a host is refused`() {
        assertNull(WaneesRelayDiscovery.parsePointer("not an address"))
        assertNull(WaneesRelayDiscovery.parsePointer("ftp://relay.example.org"))
    }

    @Test
    fun `the default base is the pointer, never a relay address`() {
        assertEquals("https://barnda.onegym.dpdns.org/wanees-relay.txt", NanoMuseCloud.DEFAULT_BASE)
    }
}
