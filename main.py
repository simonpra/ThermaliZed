import argparse
from src.gui.app import ThermalApp

def main():
    parser = argparse.ArgumentParser(description='ThermaliZed - Thermal Camera Viewer')
    parser.add_argument('--debug', action='store_true', help='Enable debug output')
    parser.add_argument('--simulate', action='store_true', help='Use a simulated camera (no hardware needed)')
    args = parser.parse_args()
    
    try:
        app = ThermalApp(simulate=args.simulate)
        app.mainloop()
    except Exception as e:
        print(f"Failed to start the application: {e}")

if __name__ == '__main__':
    main()
