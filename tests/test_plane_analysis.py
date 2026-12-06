from backend.loaders.geology_loader import load_geology
from backend.analysis.plane_analysis import PlaneAnalysis


def main():
    faults, contacts = load_geology()

    fault = faults[0]

    result = PlaneAnalysis.fit_plane(fault.points)

    print()
    print("RESULT")
    print("------------------")

    print("Strike       :", round(result["strike"], 1))
    print("Dip          :", round(result["dip"], 1))
    print("DipDirection :", round(result["dip_direction"], 1))

    print()
    print("Normal")
    print(result["normal"])

    print()
    print("Centroid")
    print(result["centroid"])


if __name__ == "__main__":
    main()