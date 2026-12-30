using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

public class CameraMount
{
    const double Mm = .001;
    const int DownwardAngle = 60;
    const double FrameBack = 1, FrameThickness = 3, BeamThickness = 6;
    const double FrameFront = FrameBack + FrameThickness;
    const double BoardSeat = FrameFront + 3;
    static readonly double Sine = Math.Sin(DownwardAngle * Math.PI / 180);
    static readonly double Cosine = Math.Cos(DownwardAngle * Math.PI / 180);
    readonly ISldWorks app;
    readonly IMathUtility math;
    IModelDoc2 doc;
    IFeature front, top, right;

    CameraMount(ISldWorks application)
    {
        app = application;
        math = (IMathUtility)app.GetMathUtility();
    }

    public static void Run(string folder, bool connectOnly)
    {
        var app = (ISldWorks)Marshal.GetActiveObject("SldWorks.Application");
        Console.WriteLine("SOLIDWORKS " + app.RevisionNumber() + " PID " + app.GetProcessID());
        if (!connectOnly) new CameraMount(app).Build(folder);
    }

    static double[] Point(double x, double y, double z) { return new[] { x * Mm, y * Mm, z * Mm }; }

    // U follows the camera board upward. N points from its back toward the lens.
    static double[] Plate(double x, double u, double n = 0)
    {
        return Point(x, 14 + Cosine * u - Sine * n, 28 + Sine * u + Cosine * n);
    }

    double[] Local(double[] p, IMathTransform transform)
    {
        return (double[])((IMathPoint)((IMathPoint)math.CreatePoint(p)).MultiplyTransform(transform)).ArrayData;
    }

    IFeature Start(string name, Func<bool> select, out IMathTransform transform)
    {
        doc.ClearSelection2(true);
        if (!select()) throw new Exception("Selection failed: " + name);
        doc.SketchManager.InsertSketch(true);
        var sketch = (ISketch)doc.GetActiveSketch2();
        if (sketch == null) throw new Exception("Cannot open sketch: " + name);
        transform = (IMathTransform)sketch.ModelToSketchTransform;
        var feature = (IFeature)sketch;
        feature.Name = name;
        doc.SketchManager.AddToDB = true;
        return feature;
    }

    void Finish(IFeature sketch)
    {
        doc.SketchManager.AddToDB = false;
        doc.SketchManager.InsertSketch(true);
        doc.ClearSelection2(true);
        if (!sketch.Select2(false, 0)) throw new Exception("Cannot select " + sketch.Name);
    }

    void Polygon(IMathTransform transform, params double[][] points)
    {
        for (int i = 0; i < points.Length; i++)
        {
            var a = Local(points[i], transform);
            var b = Local(points[(i + 1) % points.Length], transform);
            if (doc.SketchManager.CreateLine(a[0], a[1], 0, b[0], b[1], 0) == null)
                throw new Exception("Cannot create sketch line");
        }
    }

    void Circle(IMathTransform transform, double[] point, double diameter)
    {
        var p = Local(point, transform);
        if (doc.SketchManager.CreateCircleByRadius(p[0], p[1], 0, diameter * Mm / 2) == null)
            throw new Exception("Cannot create sketch circle");
    }

    IFeature Boss(string name, IFeature sketch, double depth, double offset, bool midPlane, bool flip)
    {
        Finish(sketch);
        var result = (IFeature)doc.FeatureManager.FeatureExtrusion3(true, false, flip, midPlane ? 6 : 0, 0,
            depth * Mm, 0, false, false, false, false, 0, 0, false, false, false, false,
            true, true, true, Math.Abs(offset) < 1e-9 ? 0 : 3, Math.Abs(offset), offset < 0);
        if (result == null) throw new Exception("Cannot extrude " + name);
        result.Name = name;
        return result;
    }

    void Cut(string name, IFeature sketch, double depth, double offset)
    {
        Finish(sketch);
        var result = (IFeature)doc.FeatureManager.FeatureCut4(true, false, false, 6, 0, depth * Mm, 0,
            false, false, false, false, 0, 0, false, false, false, false,
            false, true, true, false, true, false,
            Math.Abs(offset) < 1e-9 ? 0 : 3, Math.Abs(offset), offset < 0, false);
        if (result == null) throw new Exception("Cannot cut " + name);
        result.Name = name;
    }

    IBody2 Body()
    {
        var bodies = (object[])((IPartDoc)doc).GetBodies2((int)swBodyType_e.swSolidBody, false);
        if (bodies == null || bodies.Length != 1) throw new Exception("Expected one solid body");
        return (IBody2)bodies[0];
    }

    double Volume()
    {
        return ((double[])Body().GetMassProperties(1))[3] * 1e9;
    }

    static void Check(string name, double value, double expected)
    {
        if (Math.Abs(value - expected) > .025)
            throw new Exception(name + ": expected " + expected + ", measured " + value);
    }

    IFace2 TiltFace(double n)
    {
        foreach (object item in (object[])Body().GetFaces())
        {
            var face = (IFace2)item;
            var normal = face.Normal as double[];
            if (normal == null || Math.Abs(-Sine * normal[1] + Cosine * normal[2]) < .999999) continue;
            var surface = (ISurface)face.GetSurface();
            if (!surface.IsPlane()) continue;
            var p = (double[])face.GetClosestPointOn(0, 14 * Mm, 28 * Mm);
            double offset = (-Sine * (p[1] - 14 * Mm) + Cosine * (p[2] - 28 * Mm)) / Mm;
            if (Math.Abs(offset - n) < .001) return face;
        }
        throw new Exception("Cannot find mounting face at offset " + n);
    }

    void Save(string path)
    {
        int error = 0, warning = 0;
        if (!doc.Extension.SaveAs(path, 0, (int)swSaveAsOptions_e.swSaveAsOptions_Silent, null,
            ref error, ref warning) || error != 0 || !File.Exists(path))
            throw new IOException("Saving " + path + " failed: " + error + " / " + warning);
        Console.WriteLine(path + " warnings=" + warning);
    }

    void NewDocument(bool assembly = false)
    {
        string template = Path.Combine(@"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2025\templates",
            assembly ? "gb_assembly.asmdot" : "gb_part.prtdot");
        doc = (IModelDoc2)app.NewDocument(template, 0, 0, 0);
        if (doc == null) throw new Exception("Cannot create document from template");
        if (assembly) return;
        var planes = new List<IFeature>();
        for (var f = (IFeature)doc.FirstFeature(); f != null; f = (IFeature)f.GetNextFeature())
            if (f.GetTypeName2() == "RefPlane") planes.Add(f);
        front = planes[0];
        top = planes[1];
        right = planes[2];
    }

    void Rebuild()
    {
        if (!doc.ForceRebuild3(false)) throw new Exception("Rebuild failed");
        for (var f = (IFeature)doc.FirstFeature(); f != null; f = (IFeature)f.GetNextFeature())
        {
            bool warning;
            int error = f.GetErrorCode2(out warning);
            if (error != 0 && !warning) throw new Exception(f.Name + ": feature error " + error);
        }
    }

    void Bracket(string part, string step)
    {
        NewDocument();
        IMathTransform t;
        var sk = Start("套筒外径 Ø19", () => top.Select2(false, 0), out t);
        Circle(t, Point(0, -9, 0), 19);
        Boss("立杆套筒 18 mm", sk, 18, Local(Point(0, -9, 0), t)[2], true, false);

        sk = Start("夹耳轮廓", () => top.Select2(false, 0), out t);
        Polygon(t, Point(-8,-9,-15.5), Point(8,-9,-15.5), Point(8,-9,-4), Point(-8,-9,-4));
        Boss("M3 锁紧夹耳", sk, 18, Local(Point(0,-9,0), t)[2], true, false);

        const double ribWidth = 18;
        var rib = new[] { Point(0,-16,5.8), Point(0,-16,12), Point(0,3,10),
            Point(0,5.5,12.5), Plate(0,10.5,FrameBack), Plate(0,17.5,FrameBack),
            Plate(0,17.5,FrameBack-9), Point(0,11,6.1) };
        double area = 0;
        for (int i = 0; i < rib.Length; i++)
        {
            var a = rib[i];
            var b = rib[(i+1)%rib.Length];
            area += a[1]*b[2] - a[2]*b[1];
        }
        double sleeveVolume = Volume();
        sk = Start("斜撑侧轮廓 · 沿套筒侧壁下搭16 mm", () => right.Select2(false, 0), out t);
        Polygon(t, rib);
        Boss("18 mm 宽居中斜撑与套筒侧壁一体连接", sk, ribWidth, 0, true, false);
        double overlap = Math.Abs(area)/(2*Mm*Mm)*ribWidth - (Volume()-sleeveVolume);
        if (overlap < 200) throw new Exception("Insufficient solid overlap at sleeve joint: " + overlap);
        Console.WriteLine("Rib-to-sleeve solid overlap before merge: " + overlap.ToString("F1") + " mm^3.");

        var ribFace = (IEntity)TiltFace(FrameBack);
        sk = Start("托架横梁背部加厚区 · 20×8 mm", () => ribFace.Select4(false, null), out t);
        Polygon(t, Plate(-10,10,FrameBack), Plate(10,10,FrameBack),
            Plate(10,18,FrameBack), Plate(-10,18,FrameBack));
        double ribVolume = Volume();
        Boss("横梁背部加厚 6 mm · 与斜撑搭接", sk, BeamThickness, 0,
            false, Local(Plate(0,0,FrameBack-1),t)[2] < 0);
        double beamOverlap = 20*8*BeamThickness - (Volume()-ribVolume);
        if (beamOverlap < 250) throw new Exception("Insufficient solid overlap at the camera frame: " + beamOverlap);
        Console.WriteLine("Rib-to-frame reinforcement overlap before merge: " + beamOverlap.ToString("F1") + " mm^3.");

        var beamFace = (IEntity)TiltFace(FrameBack);
        sk = Start("U 形托架轮廓", () => beamFace.Select4(false, null), out t);
        Polygon(t, Plate(-18,-18,FrameBack), Plate(-10,-18,FrameBack),
            Plate(-10,10,FrameBack), Plate(10,10,FrameBack), Plate(10,-18,FrameBack),
            Plate(18,-18,FrameBack), Plate(18,18,FrameBack), Plate(-18,18,FrameBack));
        Boss(DownwardAngle + "° 俯拍托架 3 mm", sk, FrameThickness, 0,
            false, Local(Plate(0,0,FrameFront), t)[2] < 0);

        var frame = (IEntity)TiltFace(FrameFront);
        // +X is right and +U is up when viewed from the lens side.
        int[,] mountCorners = {{-1, -1}, {-1, 1}, {1, 1}};
        sk = Start("PCB 三角支承 · 右下角留空", () => frame.Select4(false, null), out t);
        double k = Math.Sqrt(.5);
        double[,] pad = {{-2.7,-2},{2.7,-2},{3.5,-1.2},{3.5,1.2},
            {2.7,2},{-2.7,2},{-3.5,1.2},{-3.5,-1.2}};
        for (int corner=0; corner<mountCorners.GetLength(0); corner++)
        {
            int x = mountCorners[corner,0], u = mountCorners[corner,1];
            var points = new double[pad.GetLength(0)][];
            for (int i=0; i<points.Length; i++)
                points[i] = Plate(13*x+k*(x*pad[i,0]-u*pad[i,1]),
                    13*u+k*(u*pad[i,0]+x*pad[i,1]), FrameFront);
            Polygon(t, points);
        }
        Boss("三处垫台 3 mm · PCB 背面避空", sk, BoardSeat-FrameFront, 0,
            false, Local(Plate(0,0,BoardSeat), t)[2] < 0);

        foreach (int pitch in new[] {24, 28})
        {
            var seat = (IEntity)TiltFace(BoardSeat);
            sk = Start(pitch + " mm 三角孔位", () => seat.Select4(false, null), out t);
            int count = mountCorners.GetLength(0);
            for (int corner=0; corner<count; corner++)
                Circle(t, Plate(mountCorners[corner,0]*pitch/2.0,
                    mountCorners[corner,1]*pitch/2.0, BoardSeat), 2);
            double initial = Volume();
            Cut(pitch + " × " + pitch + " mm · 3×Ø2 通孔", sk, 14, 0);
            Check(pitch + " mm pattern cut volume", initial - Volume(), count * Math.PI * (BoardSeat-FrameBack));
        }

        sk = Start("Ø10.3 立杆配合孔", () => top.Select2(false, 0), out t);
        Circle(t, Point(0,-9,0), 10.3);
        double before = Volume();
        Cut("Ø10.3 套杆通孔", sk, 20, Local(Point(0,-9,0), t)[2]);
        Check("Rod bore volume", before - Volume(), Math.PI * 5.15 * 5.15 * 18);

        sk = Start("1.7 mm 夹紧开口轮廓", () => top.Select2(false, 0), out t);
        Polygon(t, Point(-.85,-9,-17), Point(.85,-9,-17), Point(.85,-9,0), Point(-.85,-9,0));
        Cut("套筒夹紧开口 1.7 mm", sk, 20, Local(Point(0,-9,0), t)[2]);

        sk = Start("M3 横向锁紧孔", () => right.Select2(false, 0), out t);
        Circle(t, Point(0,-9,-11.7), 3.3);
        before = Volume();
        Cut("夹耳 2×Ø3.3 通孔", sk, 18, 0);
        Check("Clamp screw bore volume", before - Volume(), Math.PI * 1.65 * 1.65 * 14.3);

        Rebuild();
        var normal = (double[])TiltFace(BoardSeat).Normal;
        Check("Optical axis angle below horizontal", Math.Asin(-normal[1]) * 180 / Math.PI, DownwardAngle);
        Console.WriteLine("Verified: 1 solid, volume " + Volume().ToString("F3") + " mm^3, "
            + DownwardAngle + " degrees below horizontal, six Ø2 camera holes, rod and clamp bores.");
        SetView(.06,-Sine,Cosine);
        Save(part);
        Save(step);
        Save(Path.Combine(Path.GetDirectoryName(part), "安装面六孔预览.PNG"));
    }

    void Color(IFeature feature, double r, double g, double b)
    {
        feature.SetMaterialPropertyValues2(new[] {r,g,b,.6,.75,.3,.45,0,0}, 1, null);
    }

    IFeature ReferenceBox(string name, double x0, double x1, double y0, double y1, double z0, double z1)
    {
        double z = (z0+z1)/2;
        IMathTransform t;
        var sk = Start(name + "轮廓", () => front.Select2(false, 0), out t);
        Polygon(t, Point(x0,y0,z), Point(x1,y0,z), Point(x1,y1,z), Point(x0,y1,z));
        return Boss(name, sk, z1-z0, Local(Point(0,0,z),t)[2], true, false);
    }

    IFeature ReferenceCylinder(string name, double z0, double z1, double diameter)
    {
        double z = (z0+z1)/2;
        IMathTransform t;
        var sk = Start(name + "轮廓", () => front.Select2(false, 0), out t);
        Circle(t, Point(0,0,z), diameter);
        return Boss(name, sk, z1-z0, Local(Point(0,0,z),t)[2], true, false);
    }

    void Camera(string path)
    {
        NewDocument();
        Color(ReferenceBox("摄像头 PCB 示意", -18.5,18.5,-18.5,18.5,0,1.6), .08,.39,.27);
        IMathTransform t;
        var sk = Start("PCB 双规格四角孔位", () => front.Select2(false, 0), out t);
        foreach (int pitch in new[] {12,14})
            foreach (int x in new[] {-1,1})
                foreach (int y in new[] {-1,1})
                    Circle(t, Point(pitch*x,pitch*y,0), 2);
        Cut("PCB 8×Ø2 孔", sk, 4, 0);
        Color(ReferenceCylinder("镜头圆柱外壳示意", 1.6,11.6,18), .09,.12,.16);
        Color(ReferenceCylinder("镜头前端光学面", 11.55,11.85,11), .15,.39,.60);
        Color(ReferenceBox("PCB 背面插头示意", -9,3,-18,-11,-4,0), .90,.86,.72);
        double z = -2.55;
        sk = Start("从 U 形开口出线后绕过立杆", () => front.Select2(false, 0), out t);
        Polygon(t, Point(-8,-17.9,z), Point(-3,-17.9,z), Point(-3,-20.25,z),
            Point(-12,-20.25,z), Point(-14,-27,z), Point(-17,-27,z),
            Point(-14,-18.75,z), Point(-8,-18.75,z));
        Color(Boss("线束由下方出口绕开套筒", sk, 1.7, Local(Point(0,0,z),t)[2], true, false), .16,.19,.22);
        Rebuild();
        Body();
        Save(path);
    }

    void Rod(string path)
    {
        NewDocument();
        IMathTransform t;
        var sk = Start("Ø10 圆杆截面", () => top.Select2(false, 0), out t);
        Circle(t, Point(0,-31,0), 10);
        Circle(t, Point(0,-31,0), 8);
        Color(Boss("Ø10 竖直安装杆示意", sk, 60, Local(Point(0,-31,0),t)[2], true, false), .29,.32,.38);
        Rebuild();
        Body();
        Save(path);
    }

    void Place(IAssemblyDoc assembly, string file, double[] transform)
    {
        var component = (IComponent2)assembly.AddComponent5(file, 0, "", false, "", 0, 0, 0);
        if (component == null) throw new Exception("Cannot insert " + file);
        if (component.IsFixed())
        {
            if (!component.Select4(false, null, false)) throw new Exception("Cannot select " + file);
            assembly.UnfixComponent();
        }
        component.Transform2 = (MathTransform)math.CreateTransform(transform);
        var actual = (double[])component.Transform2.ArrayData;
        for (int i=0; i<13; i++)
            if (Math.Abs(actual[i] - transform[i]) > 1e-7) throw new Exception("Unexpected pose: " + file);
        if (!component.Select4(false, null, false)) throw new Exception("Cannot select " + file);
        assembly.FixComponent();
        doc.ClearSelection2(true);
    }

    void Assembly(string bracket, string camera, string rod, string output)
    {
        NewDocument(true);
        var assembly = (IAssemblyDoc)doc;
        var identity = new double[] {1,0,0,0,1,0,0,0,1,0,0,0,1,0,0,0};
        Place(assembly, bracket, identity);
        Place(assembly, rod, identity);
        var origin = Plate(0,0,BoardSeat);
        Place(assembly, camera, new[] {1d,0,0,0,Cosine,Sine,0,-Sine,Cosine,
            origin[0],origin[1],origin[2],1,0,0,0});
        Rebuild();
        var interference = (IInterferenceDetectionMgr)assembly.InterferenceDetectionManager;
        interference.TreatCoincidenceAsInterference = false;
        var hits = (object[])interference.GetInterferences();
        if (hits != null && hits.Length != 0)
        {
            foreach (object item in hits)
            {
                var hit = (IInterference)item;
                Console.WriteLine("Interference " + hit.Volume * 1e9 + " mm^3 at "
                    + String.Join(" ", (double[])((IBody2)hit.GetInterferenceBody()).GetBodyBox()));
            }
            interference.Done();
            throw new Exception("Assembly interference count: " + hits.Length);
        }
        interference.Done();
        Console.WriteLine("Verified assembly: bracket, camera reference and Ø10 rod; zero solid interference.");

        SetView(.77,-.43,.94);
        Save(output);
        Save(Path.Combine(Path.GetDirectoryName(output), "摄像头安装预览.PNG"));
    }

    void SetView(double x, double y, double z)
    {
        doc.ClearSelection2(true);
        double l=Math.Sqrt(x*x+y*y+z*z);
        x/=l; y/=l; z/=l;
        double h=Math.Sqrt(x*x+z*z), rx=z/h, rz=-x/h;
        var view = (IModelView)doc.ActiveView;
        view.Orientation3 = (MathTransform)math.CreateTransform(new[]
            {rx,y*rz,x, 0,z*rx-x*rz,y, rz,-y*rx,z, 0,0,0,1,0,0,0});
        doc.ViewDisplayShaded();
        doc.ViewZoomtofit2();
        doc.GraphicsRedraw2();
    }

    void Build(string folder)
    {
        string revision = Path.Combine(folder, "六孔版");
        Directory.CreateDirectory(revision);
        string part = Path.Combine(revision, "摄像头支架_60度_六孔.SLDPRT");
        string step = Path.ChangeExtension(part, ".STEP");
        string camera = Path.Combine(revision, "摄像头_六孔版安装示意.SLDPRT");
        string rod = Path.Combine(revision, "Ø10立杆_六孔版安装示意.SLDPRT");
        string assembly = Path.Combine(revision, "摄像头支架_六孔版装配.SLDASM");
        if (File.Exists(assembly)) throw new IOException("Output already exists: " + assembly);
        if (File.Exists(part) != File.Exists(step)) throw new IOException("Incomplete bracket export");
        if (!File.Exists(part)) Bracket(part, step);
        if (!File.Exists(camera)) Camera(camera);
        if (!File.Exists(rod)) Rod(rod);
        Assembly(part, camera, rod, assembly);
    }
}
