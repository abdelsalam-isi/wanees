package io.github.nanomuse.cloud

/**
 * What the person typed into the sign-in box, before the relay sees it. Text-message codes
 * go to mainland-China numbers only (`phone_region` at the relay): a number from anywhere
 * else is told so on the screen, before a code is asked for, and pointed to e-mail.
 */
object SignInIdentifier {
    /** Digits, with the usual spaces, dashes and dots people type between them. */
    private val separators = Regex("[\\s\\-.()]")

    /** A phone number rather than an address: it opens with a digit or a plus and has no letters. */
    fun looksLikePhone(input: String): Boolean {
        val t = input.trim()
        if (t.isEmpty()) return false
        if (!(t[0].isDigit() || t[0] == '+')) return false
        return t.none { it.isLetter() || it == '@' }
    }

    /** A mainland-China mobile number: eleven digits starting with 1, with or without +86 / 0086 in front. */
    fun isMainlandPhone(input: String): Boolean {
        var digits = separators.replace(input.trim(), "")
        if (digits.startsWith("+")) {
            digits = digits.substring(1)
            if (!digits.startsWith("86")) return false
            digits = digits.substring(2)
        } else if (digits.startsWith("0086")) {
            digits = digits.substring(4)
        } else if (digits.startsWith("86") && digits.length == 13) {
            digits = digits.substring(2)
        }
        return digits.length == 11 && digits[0] == '1' && digits.all { it.isDigit() }
    }

    /**
     * Wanees: our relay texts any E.164 number and Egyptian local numbers
     * (01xxxxxxxxx, normalized to +20 before sending). A number is only
     * unsupported when it can no longer become one of those. Still typing
     * is not a verdict yet: fewer than 7 digits, or a prefix that can still
     * grow into a supported number.
     */
    fun phoneOutsideMainland(input: String): Boolean {
        if (!looksLikePhone(input)) return false
        val digitCount = input.count { it.isDigit() }
        if (digitCount < 7) return false
        if (isSupportedPhone(input)) return false
        return !couldBecomeSupported(input)
    }

    /** E.164, an Egyptian local mobile, or a mainland mobile. */
    fun isSupportedPhone(input: String): Boolean {
        val digits = separators.replace(input.trim(), "")
        if (Regex("^\\+[1-9]\\d{7,14}$").matches(digits)) return true
        if (Regex("^01\\d{9}$").matches(digits)) return true
        return isMainlandPhone(input)
    }

    private fun couldBecomeSupported(input: String): Boolean {
        val digits = separators.replace(input.trim(), "")
        if (digits.startsWith("+")) return digits.length < 16 && digits.drop(1).all { it.isDigit() }
        if (digits.startsWith("00")) return digits.length < 17
        if (digits.startsWith("01")) return digits.length < 11
        if (digits == "0") return true
        return couldBecomeMainland(input)
    }

    /** Wanees: the form the relay parses: Egyptian locals gain +20, separators go. */
    fun normalizeForRelay(input: String): String {
        val t = input.trim()
        if (!looksLikePhone(t)) return t
        var digits = separators.replace(t, "")
        digits = when {
            digits.startsWith("0020") -> "+20" + digits.substring(4)
            digits.startsWith("00") -> "+" + digits.substring(2)
            Regex("^01\\d{9}$").matches(digits) -> "+20" + digits.substring(1)
            else -> digits
        }
        return digits
    }

    /**
     * Whether more digits could still make [input] a mainland number: no country code, `+86`,
     * `0086` or a bare `86` in front, and after it a `1` followed by fewer than ten digits.
     * Eleven or more digits after the prefix, or another first digit, is a verdict.
     */
    fun couldBecomeMainland(input: String): Boolean {
        var digits = separators.replace(input.trim(), "")
        when {
            digits.startsWith("+86") -> digits = digits.substring(3)
            digits.startsWith("+") -> return false
            digits.startsWith("0086") -> digits = digits.substring(4)
            // a bare 86 before a 1: the country code of a number not finished yet (isMainlandPhone
            // reads it so once there are thirteen digits)
            digits.startsWith("861") && digits.length < 13 -> digits = digits.substring(2)
        }
        if (!digits.all { it.isDigit() }) return false
        return digits.isNotEmpty() && digits[0] == '1' && digits.length < 11
    }
}
