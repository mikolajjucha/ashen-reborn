#include "../Unreal/Source/Ashen02/AshenLook.h"

#include <cassert>
#include <cstdio>
#include <random>
#include <vector>

using namespace AshenLook;

constexpr double Gain = 0.06622;
constexpr Calibration Profile{Gain, -Gain, -89, 89};

Angles Apply(Angles A, int X, int Y)
{
    return {std::clamp(A.Pitch + Y * Gain, -89.0, 89.0), Wrap(A.Yaw - X * Gain)};
}

void CheckEdges()
{
    OnsetProbe Probe;
    Probe.Observe(Ms, {});
    Probe.Observe(400 * Ms, {});
    Probe.Push(410 * Ms, 7, 0);
    assert(Probe.Observe(420 * Ms, {}) < 0);
    assert(Probe.Observe(450 * Ms, {0, -0.5}) == 40);
    assert(Probe.Observe(460 * Ms, {0, -1.0}) < 0);

    Predictor P(Profile);
    P.Observe(1 * Ms, {88.9, -179});
    P.Push(2 * Ms, 50, 20);
    const Angles Predicted = P.Tick(2 * Ms);
    assert(Predicted.Pitch == 89 && Predicted.Yaw > 170);
    P.Observe(40 * Ms, Predicted);
    assert(P.ResponseMs() == 38);
    assert(Error(Predicted, P.Tick(40 * Ms)) < 1e-8);
    P.Observe(39 * Ms, {});
    assert(Error(Predicted, P.Tick(41 * Ms)) < 1e-8);
    P.Observe(42 * Ms, {0, 15});
    assert(Error({0, 15}, P.Tick(42 * Ms)) < 1e-8);
    P.Reset();
    P.Push(43 * Ms, 50, 20);
    P.Observe(45 * Ms, {21, 15});
    assert(Error({21, 15}, P.Tick(45 * Ms)) < 1e-8);

    Predictor Idle(Profile);
    Idle.Observe(Ms, {});
    Idle.Push(2 * Ms, 50, 0);
    const Angles Before = Idle.Tick(221 * Ms);
    assert(Error(Before, Idle.Tick(222 * Ms)) < 1e-8);
    Idle.Push(250 * Ms, 50, 0);
    assert(Error({}, Idle.Tick(287 * Ms)) < 1e-8);
    assert(Error({}, Idle.Tick(1002 * Ms)) < 1e-8);
}

struct Motion { int At, X, Y; };

int main()
{
    CheckEdges();
    std::mt19937 Random(21);
    std::uniform_int_distribution<int> Delay(30, 180);
    std::vector<Motion> Queue;
    Predictor P(Profile);
    Angles Source{5, 177}, Ideal = Source;
    double MaxLocalError = 0, MaxSourceGap = 0, MaxIdleStep = 0;
    int Lost = 0, RxLost = 0, LastError = 0, LastIgnoredError = 0;
    int LastDue = 0, Sent = 0;
    std::size_t Next = 0;
    Angles Display = Source;
    P.Observe(Ms, Source);
    for (int T = 2; T < 4400; ++T)
    {
        const bool Ignored = T >= 2000 && T < 3000;
        if (T % 8 == 0 && (T < 1800 || Ignored || (T >= 3000 && T < 3800)))
        {
            const int X = T / 160 % 2 ? -25 : 31;
            const int Y = T / 320 % 2 ? -37 : 42;
            P.Push(T * Ms, X, Y);
            ++Sent;
            if (Ignored)
                Ideal = Source;
            else
            {
                if (Sent % 20 == 0)
                    ++Lost;
                else
                {
                    LastDue = std::max(LastDue, T + Delay(Random));
                    Queue.push_back({LastDue, X, Y});
                    Ideal = Apply(Ideal, X, Y);
                }
            }
        }
        while (Next < Queue.size() && Queue[Next].At <= T)
        {
            const auto M = Queue[Next++];
            Source = Apply(Source, M.X, M.Y);
        }
        if (T % 10 == 0)
        {
            if (T % 200 == 0)
                ++RxLost;
            else
                P.Observe(T * Ms, {std::round(Source.Pitch * 10) / 10, std::round(Source.Yaw * 10) / 10});
        }
        const Angles Previous = Display;
        Display = P.Tick(T * Ms);
        assert(std::isfinite(Display.Pitch) && std::isfinite(Display.Yaw));
        assert(Display.Pitch >= -89 && Display.Pitch <= 89);
        if (!Ignored)
            MaxLocalError = std::max(MaxLocalError, Error(Display, Ideal));
        MaxSourceGap = std::max(MaxSourceGap, Error(Display, Source));
        if (Ignored && T % 8 != 0)
            MaxIdleStep = std::max(MaxIdleStep, Error(Display, Previous));
        if (T > 3800 && Error(Display, Source) > 0.08)
            LastError = T;
        if (Ignored && Error(Display, Source) > 0.08)
            LastIgnoredError = T;
    }
    assert(Lost > 0 && RxLost > 0);
    assert(Error(Display, Source) <= 0.08 && LastError <= 4085);
    assert(LastIgnoredError <= 2300);
    assert(MaxIdleStep < 2);
    std::printf("max local error %.2f deg, max Source gap %.2f deg, ignored step %.2f deg/ms\n",
                MaxLocalError, MaxSourceGap, MaxIdleStep);
    std::printf("settled within quantization: %d ms after final input, %d ms after ignore starts; drops %d input / %d sample\n",
                std::max(0, LastError + 1 - 3792), std::max(0, LastIgnoredError + 1 - 2000), Lost, RxLost);
}
