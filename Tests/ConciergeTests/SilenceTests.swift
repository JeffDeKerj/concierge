import Foundation
import Testing
@testable import Concierge

struct SilenceTests {
    @Test func silenceLastsUntilItsTime() {
        var s = ConciergeSettings()
        let now = Date()
        #expect(!s.isSilenced(at: now))
        s.silence(until: Silence.forAnHour(from: now))
        #expect(s.isSilenced(at: now))
        #expect(!s.isSilenced(at: now.addingTimeInterval(3700)))
        s.silence(until: nil)
        #expect(!s.isSilenced(at: now))
    }

    @Test func quietOutsideTheSpeakingHours() {
        let s = ConciergeSettings()
        let day = Calendar.current.startOfDay(for: Date())
        func at(_ h: Int, _ m: Int = 0) -> Date { day.addingTimeInterval(TimeInterval(h * 3600 + m * 60)) }
        #expect(s.speakTo == "17:00")
        #expect(!s.keepsQuiet(at: at(12)))
        #expect(!s.keepsQuiet(at: at(16, 59)))
        #expect(s.keepsQuiet(at: at(17)))
        #expect(s.keepsQuiet(at: at(23, 30)))
        #expect(s.keepsQuiet(at: at(3)))
        #expect(s.keepsQuiet(at: at(8, 29)))
        var open = s
        open.speakTo = "nonsense"
        #expect(!open.keepsQuiet(at: at(23)))
    }

    @Test func theMuteButtonHoldsUntilUnmuted() {
        var s = ConciergeSettings()
        let now = Date()
        s.silence(until: Silence.untilUnmuted)
        #expect(Silence.isUntilUnmuted(s.silenceUntil))
        #expect(s.isSilenced(at: now.addingTimeInterval(400 * 86400)))
        s.silence(until: nil)
        #expect(!s.isSilenced(at: now))
    }

    @Test func untilTomorrowEndsAtMidnight() {
        let now = Date()
        let end = Silence.untilTomorrow(from: now)
        #expect(Calendar.current.isDate(end, inSameDayAs: now.addingTimeInterval(86400)))
        #expect(Calendar.current.component(.hour, from: end) == 0)
    }

    @Test func voicesAreEnglishAndNotNovelty() {
        for v in Speaker.voices() {
            #expect(v.language.hasPrefix("en"))
            #expect(!v.voiceTraits.contains(.isNoveltyVoice))
        }
    }
}
