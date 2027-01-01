#include "AshenTerrainImport.h"
#include "Engine/StaticMesh.h"
#include "MeshDescription.h"
#include "StaticMeshAttributes.h"
#include "Misc/FileHelper.h"
#include "Serialization/MemoryReader.h"

#if WITH_EDITOR
namespace AshenGrid
{
struct FQuad
{
    FVector3f P[4]; // TL, TR, BL, BR, centimetres
    FVector3f N[4];
};

static FIntVector Key(FVector3f V)
{
    return FIntVector(FMath::RoundToInt(V.X), FMath::RoundToInt(V.Y), FMath::RoundToInt(V.Z));
}

static int32 Corner(const FQuad& Q, FVector3f P)
{
    for (int32 I=0; I<4; ++I)
        if (P.Equals(Q.P[I], .015f)) return I;
    return INDEX_NONE;
}

// Keep slots, original vertex instances (including vertex alpha and every UV
// channel) and the original face winding. Only two corners per quad change.
static int32 Flip(FMeshDescription& D, const TArray<FQuad>& Quads, const FString& File)
{
    struct FPair
    {
        TArray<FTriangleID,TInlineAllocator<2>> Candidates[4];
        FTriangleID Face[2];
        FVertexInstanceID Wedge[4];
        bool Done = false;
    };
    TArray<FPair> Pairs;
    Pairs.SetNum(Quads.Num());
    TMultiMap<FIntVector,int32> ByPoint;
    for (int32 J=0; J<Quads.Num(); ++J)
        for (auto P : Quads[J].P)
        {
            // Interchange rounds positions to float. Include both bins if
            // the tolerance straddles a rounding boundary.
            const auto Lo = Key(P-FVector3f(.015f)), Hi = Key(P+FVector3f(.015f));
            for (int32 X=Lo.X; X<=Hi.X; ++X)
                for (int32 Y=Lo.Y; Y<=Hi.Y; ++Y)
                    for (int32 Z=Lo.Z; Z<=Hi.Z; ++Z)
                        ByPoint.Add(FIntVector(X,Y,Z), J);
        }
    const auto Pos = D.GetVertexPositions();
    for (auto Id : D.Triangles().GetElementIDs())
    {
        const auto V = D.GetTriangleVertices(Id);
        const FIntVector FirstKey = Key(Pos[V[0]]);
        for (auto It=ByPoint.CreateConstKeyIterator(FirstKey); It; ++It)
        {
            const int32 J = It.Value();
            int32 Mask=0;
            for (auto Vertex : V)
            {
                const int32 C = Corner(Quads[J], Pos[Vertex]);
                if (C >= 0) Mask |= 1 << C;
            }
            const int32 Slot = Mask==11 ? 0 : Mask==13 ? 1 : Mask==7 ? 2 : Mask==14 ? 3 : INDEX_NONE;
            if (Slot!=INDEX_NONE) Pairs[J].Candidates[Slot].AddUnique(Id);
        }
    }
    // A translucent layer can share just one triangle with the rock under
    // it. Claim a whole pair from one polygon group, never one face at a time.
    TSet<FTriangleID> Taken;
    int32 Missing=0;
    for (int32 J=0; J<Pairs.Num(); ++J)
    {
        FPair& Pair = Pairs[J];
        for (int32 Offset : {0,2})
        {
            for (auto A : Pair.Candidates[Offset])
            {
                if (Taken.Contains(A)) continue;
                for (auto B : Pair.Candidates[Offset+1])
                {
                    if (Taken.Contains(B) || D.GetTrianglePolygonGroup(A)!=D.GetTrianglePolygonGroup(B)) continue;
                    Pair.Face[0] = A;
                    Pair.Face[1] = B;
                    Pair.Done = Offset==2;
                    break;
                }
                if (Pair.Face[0]!=INDEX_NONE) break;
            }
            if (Pair.Face[0]!=INDEX_NONE) break;
        }
        if (Pair.Face[0]==INDEX_NONE)
        {
            ++Missing;
            continue;
        }
        for (auto Id : Pair.Face)
        {
            Taken.Add(Id);
            const auto V = D.GetTriangleVertices(Id);
            const auto VI = D.GetTriangleVertexInstances(Id);
            for (int32 K=0; K<3; ++K) Pair.Wedge[Corner(Quads[J],Pos[V[K]])] = VI[K];
        }
    }
    if (Missing)
    {
        UE_LOG(LogTemp, Warning, TEXT("Terrain missing %d/%d first UE %s expected %s"), Missing,
            Pairs.Num(), *D.GetVertexPosition(*D.Vertices().GetElementIDs().begin()).ToString(), *Quads[0].P[0].ToString());
        return -Missing;
    }
    auto Normals = FStaticMeshAttributes(D).GetVertexInstanceNormals();
    // Imported glTFs often have wedge UVs but no per-triangle UV index channel.
    const int32 NumUV = FStaticMeshAttributes(D).GetTriangleUVIndices().GetNumChannels();
    int32 Changed=0;
    for (int32 J=0; J<Quads.Num(); ++J)
    {
        const FPair& Pair = Pairs[J];
        if (Pair.Done) continue;
        const FQuad& Q = Quads[J];
        const auto Group = D.GetTrianglePolygonGroup(Pair.Face[0]);
        // Keep the UV element references, if the importer populated that optional channel.
        TArray<FUVID> Channels;
        Channels.SetNum(4 * NumUV);
        for (auto Id : Pair.Face)
            for (int32 K=0; K<3; ++K)
            {
                const int32 C = Corner(Q, Pos[D.GetTriangleVertices(Id)[K]]);
                Normals[D.GetTriangleVertexInstances(Id)[K]] = Q.N[C];
                for (int32 L=0; L<NumUV; ++L)
                    Channels[4*L+C] = D.GetTriangleUVIndices(Id,L)[K];
            }
        for (int32 Side=0; Side<2; ++Side)
        {
            const auto Id = Pair.Face[Side];
            const auto Old = D.GetTriangleVertexInstances(Id);
            FVertexInstanceID Next[3];
            int32 C[3];
            for (int32 K=0; K<3; ++K)
            {
                C[K] = Corner(Q, Pos[D.GetTriangleVertices(Id)[K]]);
                Next[K] = Old[K];
                if (C[K] == (Side ? 0 : 3))
                {
                    C[K] = Side ? 1 : 2;
                    Next[K] = Pair.Wedge[C[K]];
                }
            }
            TArray<FEdgeID> Edges;
            TArray<FVertexInstanceID> Instances;
            D.DeleteTriangle(Id, &Edges, &Instances);
            D.CreateTriangleWithID(Id, Group, MakeArrayView(Next));
            for (int32 L=0; L<NumUV; ++L)
            {
                FUVID IDs[3] = {Channels[4*L+C[0]], Channels[4*L+C[1]], Channels[4*L+C[2]]};
                if (IDs[0] != INDEX_NONE && IDs[1] != INDEX_NONE && IDs[2] != INDEX_NONE)
                    D.SetTriangleUVIndices(Id, MakeArrayView(IDs), L);
            }
            for (auto Edge : Edges)
                if (D.GetEdgeConnectedTriangleIDs(Edge).IsEmpty()) D.DeleteEdge(Edge);
            for (auto VI : Instances)
                if (D.GetVertexInstanceConnectedTriangleIDs(VI).IsEmpty()) D.DeleteVertexInstance(VI);
        }
        ++Changed;
    }
    // Verify the actual LOD0 topology and return UE positions to the offline
    // distance check, including the float rounding done by Interchange.
    TArray<FVector3f> Audit;
    Audit.SetNumUninitialized(4 * Quads.Num());
    for (int32 J=0; J<Quads.Num(); ++J)
    {
        for (int32 Side=0; Side<2; ++Side)
        {
            int32 Mask=0;
            for (auto V : D.GetTriangleVertices(Pairs[J].Face[Side]))
            {
                const int32 C = Corner(Quads[J], Pos[V]);
                if (C<0) return -1;
                Audit[4*J+C] = Pos[V];
                Mask |= 1 << C;
            }
            if (Mask != (Side ? 14 : 7)) return -1;
        }
    }
    const auto Raw = MakeArrayView(reinterpret_cast<const uint8*>(Audit.GetData()), Audit.Num() * int32(sizeof(FVector3f)));
    if (!FFileHelper::SaveArrayToFile(Raw, *(File + TEXT(".ue")))) return -1;
    if (Changed)
    {
        FElementIDRemappings Remap;
        D.Compact(Remap);
    }
    return Changed;
}

// L00 and the sculpted walls have already been subdivided. Move only the
// interior samples anchored to a changed quad, without replacing their relief.
struct FMove
{
    FVector3f Before, After, Normal;
};

static int32 Relief(FMeshDescription& D, FMemoryReader& Reader, int32 Count)
{
    if (Reader.TotalSize()!=8LL+int64(sizeof(FMove))*Count) return -1;
    TArray<FMove> Moves;
    Moves.SetNumUninitialized(Count);
    Reader.Serialize(Moves.GetData(), Count*int64(sizeof(FMove)));
    TMultiMap<FIntVector,int32> Lookup;
    for (int32 I=0; I<Count; ++I)
    {
        const auto P = Moves[I].Before;
        const auto Lo = Key(P-FVector3f(.015f)), Hi = Key(P+FVector3f(.015f));
        for (int32 X=Lo.X; X<=Hi.X; ++X)
            for (int32 Y=Lo.Y; Y<=Hi.Y; ++Y)
                for (int32 Z=Lo.Z; Z<=Hi.Z; ++Z)
                    Lookup.Add(FIntVector(X,Y,Z),I);
    }
    auto Pos = D.GetVertexPositions();
    auto Normals = FStaticMeshAttributes(D).GetVertexInstanceNormals();
    int32 Moved=0;
    for (auto Id : D.Vertices().GetElementIDs())
    {
        const auto P = Pos[Id];
        float Min = .015f*.015f;
        int32 Best=INDEX_NONE;
        const auto PointKey = Key(P);
        for (auto It=Lookup.CreateConstKeyIterator(PointKey); It; ++It)
        {
            const float E = (P-Moves[It.Value()].Before).SizeSquared();
            if (E<Min)
            {
                Min=E;
                Best=It.Value();
            }
        }
        if (Best==INDEX_NONE) continue;
        const auto& Move = Moves[Best];
        Pos[Id] = Move.After;
        for (auto VI : D.GetVertexVertexInstanceIDs(Id))
            if (FVector3f::DotProduct(Normals[VI],Move.Normal) > .3f)
                Normals[VI] = Move.Normal;
        ++Moved;
    }
    return Moved ? Moved : -1;
}

static int32 Projected(FMeshDescription& D, FMemoryReader& Reader, int32 Count)
{
    if (D.PolygonGroups().Num()!=1 || Count % 3 || Reader.TotalSize()!=8LL+32LL*Count) return -1;
    const auto Slot = FStaticMeshAttributes(D).GetPolygonGroupMaterialSlotNames()[*D.PolygonGroups().GetElementIDs().begin()];
    D.Empty();
    FStaticMeshAttributes Attr(D);
    Attr.Register();
    const auto Group = D.CreatePolygonGroup();
    Attr.GetPolygonGroupMaterialSlotNames()[Group] = Slot;
    auto UV = Attr.GetVertexInstanceUVs();
    UV.SetNumChannels(1);
    FVertexInstanceID Tri[3];
    for (int32 I=0; I<Count; ++I)
    {
        FVector3f P,N;
        FVector2f T;
        Reader << P << N << T;
        const auto V = D.CreateVertex();
        D.GetVertexPositions()[V] = P;
        const auto VI = D.CreateVertexInstance(V);
        Attr.GetVertexInstanceNormals()[VI] = N;
        UV.Set(VI, 0, T);
        Tri[I%3] = VI;
        if (I%3 == 2) D.CreateTriangle(Group, MakeArrayView(Tri));
    }
    return Count/3;
}
}
#endif

int32 UAshenTerrainImport::ImportGrid(UStaticMesh* Mesh, const FString& File)
{
#if WITH_EDITOR
    TArray<uint8> Bytes;
    if (!GIsEditor || !Mesh || !FFileHelper::LoadFileToArray(Bytes,*File) || Bytes.Num()<8) return -1;
    auto* D = Mesh->GetMeshDescription(0);
    if (!D) return -1;
    FMemoryReader Reader(Bytes);
    int32 Mode, Count;
    Reader << Mode << Count;
    if (Count <= 0) return -1;
    int32 Result = -1;
    if (Mode==1 && Reader.TotalSize()==8LL+Count*int64(sizeof(AshenGrid::FQuad)))
    {
        TArray<AshenGrid::FQuad> Quads;
        Quads.SetNumUninitialized(Count);
        Reader.Serialize(Quads.GetData(), Count*int64(sizeof(AshenGrid::FQuad)));
        Result = AshenGrid::Flip(*D, Quads, File);
    }
    if (Mode==2) Result = AshenGrid::Projected(*D,Reader,Count);
    if (Mode==3) Result = AshenGrid::Relief(*D,Reader,Count);
    if (Result>0)
    {
        Mesh->CommitMeshDescription(0);
        Mesh->PostEditChange();
    }
    return Result;
#else
    return -1;
#endif
}
