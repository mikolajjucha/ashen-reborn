#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>

namespace AshenLook
{
using Time = std::uint64_t; // CLOCK_MONOTONIC, nanoseconds
constexpr Time Ms = 1000000;

struct Angles
{
    double Pitch = 0;
    double Yaw = 0;
};

inline double Wrap(double Yaw) { return std::remainder(Yaw, 360.0); }

inline Angles Difference(Angles A, Angles B)
{
    return {A.Pitch - B.Pitch, Wrap(A.Yaw - B.Yaw)};
}

inline double Error(Angles A, Angles B)
{
    const Angles D = Difference(A, B);
    return std::hypot(D.Pitch, D.Yaw);
}

struct Calibration
{
    double PitchPerCount; // signed Source angles per forwarded IN01 count
    double YawPerCount;
    double MinPitch;
    double MaxPitch;
};

// First same-direction getpos change after a quiet interval. This measures
// observation at the relay, including getpos sampling and console delivery.
class OnsetProbe
{
public:
    void Reset() { *this = {}; }

    void Push(Time Sent, int DX, int DY)
    {
        if (!DX && !DY)
            return;
        if (LastSample && Sent >= LastSample && Sent - LastSample <= 100 * Ms &&
            Sent - std::max(LastInput, LastMotion) >= 300 * Ms)
        {
            Start = Sent;
            Direction = {double(DY), -double(DX)};
            Baseline = LastAngle;
        }
        LastInput = Sent;
    }

    double Observe(Time Captured, Angles Angle)
    {
        if (Captured <= LastSample)
            return -1;
        if (!LastSample || Error(Angle, LastAngle) >= 0.15)
            LastMotion = Captured;
        LastAngle = Angle;
        LastSample = Captured;
        if (!Start || Captured < Start)
            return -1;
        if (Captured - Start > 250 * Ms)
        {
            Start = 0;
            return -1;
        }
        const Angles Change = Difference(Angle, Baseline);
        if (std::hypot(Change.Pitch, Change.Yaw) < 0.20 ||
            Direction.Pitch * Change.Pitch + Direction.Yaw * Change.Yaw <= 0)
            return -1;
        const double Result = double(Captured - Start) / Ms;
        Start = 0;
        return Result;
    }

private:
    Time LastSample = 0, LastInput = 0, LastMotion = 0, Start = 0;
    Angles LastAngle{}, Baseline{}, Direction{};
};

class Predictor
{
public:
    explicit Predictor(Calibration Settings) : Settings(Settings) {}

    void Reset()
    {
        HaveSample = false;
        Muted = false;
        Count = 0;
        Correction = {};
        CorrectionAt = 0;
        LastResponseMs = -1;
    }

    void Push(Time Sent, int DX, int DY)
    {
        if (!HaveSample || Muted || (!DX && !DY) || Sent < SampleAt ||
            Sent - SampleAt > Lifetime || Count == Pending.size())
            return;
        Pending[Count++] = {Sent, {DY * Settings.PitchPerCount, DX * Settings.YawPerCount}};
    }

    // Only call for a new camera observation. Relay packets may repeat getpos.
    void Observe(Time Captured, Angles Source, Time Arrived = 0)
    {
        if (HaveSample && Captured <= SampleAt)
            return;
        if (!HaveSample)
        {
            HaveSample = true;
            Authority = Anchor = Source;
            SampleAt = Captured;
            return;
        }

        const Time At = std::max(Captured, Arrived);
        const Angles Previous = Display(At);
        const double Motion = Error(Source, Authority);
        const bool HadPrediction = Count != 0;
        SampleAt = Captured;
        Authority = Source;
        if (Motion >= SnapDegrees)
        {
            Drop(Source);
            return;
        }

        // Match a unique prefix to the observed angle. An XTest receipt says
        // nothing about whether the Source client used the motion.
        constexpr double Tolerance = 0.11;
        if (Error(Source, Anchor) > Tolerance)
        {
            Angles Expected = Anchor;
            std::size_t Match = 0;
            unsigned Matches = 0;
            for (std::size_t I = 0; I < Count && Pending[I].At <= Captured; ++I)
            {
                if (Captured - Pending[I].At > Lifetime)
                    break;
                Expected = Advance(Expected, Pending[I].Delta);
                if (Error(Source, Expected) <= Tolerance)
                {
                    Match = I + 1;
                    ++Matches;
                }
            }
            if (Matches == 1)
            {
                LastResponseMs = double(Captured - Pending[Match - 1].At) / Ms;
                std::move(Pending.begin() + Match, Pending.begin() + Count, Pending.begin());
                Count -= Match;
                Anchor = Source;
            }
        }

        if (Muted)
        {
            if (Motion > Tolerance)
                Muted = false;
            Anchor = Source;
        }
        else if (!Count)
        {
            Anchor = Source;
        }

        if (HadPrediction && Motion > 0)
        {
            if (Error(Previous, Target()) >= SnapDegrees)
                Drop(Source);
            else
                Reconcile(At, Previous);
        }
    }

    Angles Tick(Time Now)
    {
        if (Count && Now >= Pending[0].At && Now - Pending[0].At >= Lifetime)
        {
            const Angles Previous = Display(Now);
            // No unique observation within the latency budget. Wait for
            // Source motion before predicting again, including during menus.
            Count = 0;
            Muted = true;
            Anchor = Authority;
            Reconcile(Now, Previous);
        }
        return Display(Now);
    }

    double ResponseMs() const { return LastResponseMs; }

private:
    struct Input { Time At; Angles Delta; };
    static constexpr Time Lifetime = 220 * Ms;
    static constexpr Time Fade = 65 * Ms;
    static constexpr double SnapDegrees = 55;
    static constexpr double MaxPrediction = 40;

    Angles Advance(Angles From, Angles Delta) const
    {
        return {std::clamp(From.Pitch + Delta.Pitch, Settings.MinPitch, Settings.MaxPitch),
                Wrap(From.Yaw + Delta.Yaw)};
    }

    Angles Target() const
    {
        Angles Result = Authority;
        for (std::size_t I = 0; I < Count; ++I)
            Result = Advance(Result, Pending[I].Delta);
        const Angles Offset = Difference(Result, Authority);
        const double Size = std::hypot(Offset.Pitch, Offset.Yaw);
        if (Size <= MaxPrediction)
            return Result;
        return Advance(Authority, {Offset.Pitch * MaxPrediction / Size, Offset.Yaw * MaxPrediction / Size});
    }

    double Weight(Time Now) const
    {
        if (!CorrectionAt || Now >= CorrectionAt + Fade)
            return 0;
        const double U = Now <= CorrectionAt ? 1 : double(CorrectionAt + Fade - Now) / Fade;
        return U * U * (3 - 2 * U);
    }

    Angles Display(Time Now) const
    {
        const double W = Weight(Now);
        const Angles Wanted = Target();
        return W == 0 ? Wanted : Advance(Wanted, {Correction.Pitch * W, Correction.Yaw * W});
    }

    void Reconcile(Time At, Angles Previous)
    {
        const Angles Wanted = Target();
        // Keep the original deadline while trailing samples reconcile.
        if (Weight(At) == 0)
            CorrectionAt = At;
        const double W = Weight(At);
        const Angles D = Difference(Previous, Wanted);
        Correction = {D.Pitch / W, D.Yaw / W};
    }

    void Drop(Angles Source)
    {
        Count = 0;
        Correction = {};
        CorrectionAt = 0;
        Anchor = Source;
    }

    Calibration Settings;
    std::array<Input, 128> Pending{};
    std::size_t Count = 0;
    Angles Authority{}, Anchor{}, Correction{};
    Time SampleAt = 0, CorrectionAt = 0;
    bool HaveSample = false, Muted = false;
    double LastResponseMs = -1;
};
}
