// UNO Q desktop equaliser. All distances in mm, viewed from above, USB-C left.
// The PCB's lower left corner is (0,0). Y increases towards the digital header.
#include <BRepAlgoAPI_Common.hxx>
#include <BRepAlgoAPI_Cut.hxx>
#include <BRepAlgoAPI_Fuse.hxx>
#include <BRepBuilderAPI_Transform.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepFilletAPI_MakeFillet.hxx>
#include <BRepGProp.hxx>
#include <BRepMesh_IncrementalMesh.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <BRep_Tool.hxx>
#include <BRep_Builder.hxx>
#include <TopoDS_Compound.hxx>
#include <GProp_GProps.hxx>
#include <STEPControl_Writer.hxx>
#include <StlAPI_Writer.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <fstream>
#include <iostream>
#include <cmath>
using Shape = TopoDS_Shape;
struct XY {double x,y;};
constexpr double pcbX=68.58, pcbY=53.34;
constexpr XY mounts[]={{13.97,2.54},{15.24,50.8},{66.04,7.62},{66.04,35.56}};
constexpr double W=82.6,D=60,H=22.4,wall=2.2,split=11.2,base=2,boardZ=7;
constexpr double x0=(pcbX-W)/2,outerY=(pcbY-D)/2,corner=4.5;
constexpr double pilot=2.1, portY=37.83, portW=18, portLow=4.6,portHigh=14.6;
// Centres of the 104 holes on the supplied top STL, translated to PCB coordinates.
constexpr int cols=13,rows=8;
constexpr double cx=44.853,cy=12.457,dx=2.101,dy=2.0076;
constexpr double ww=31.2, wh=20, wr=2, wx=cx-ww/2, wy=cy-wh/2;
constexpr double ledX(int i){return cx+(i-(cols-1)*.5)*dx;}
constexpr double ledY(int j){return cy+(j-(rows-1)*.5)*dy;}
constexpr double ledge=1.8, slack=.25, rebate=1, seat=H-wall+rebate, film=.6;
constexpr double rim=ledge-slack;
constexpr double pi=3.141592653589793;
void require(bool ok, const char* message) { if(!ok) throw std::runtime_error(message); }
Shape box(double x,double y,double z,double w,double d,double h,double r=0){
    auto b=BRepPrimAPI_MakeBox(gp_Pnt(x,y,z),w,d,h).Shape();
    if (!r) return b;
    BRepFilletAPI_MakeFillet fillet(b);
    for(TopExp_Explorer it(b,TopAbs_EDGE);it.More();it.Next()){
        auto e=TopoDS::Edge(it.Current());
        auto a=BRep_Tool::Pnt(TopExp::FirstVertex(e)), q=BRep_Tool::Pnt(TopExp::LastVertex(e));
        if(std::abs(a.Z()-q.Z())>h*.9) fillet.Add(r,e);
    }
    return fillet.Shape();
}
Shape cyl(double x,double y,double z,double diameter,double h){
    return BRepPrimAPI_MakeCylinder(gp_Ax2({x,y,z},{0,0,1}),diameter/2,h).Shape();
}
template<class Op> Shape combine(Shape a, Shape b){
    Op op(a,b);
    require(op.IsDone(),"boolean failed");
    op.SimplifyResult();
    return op.Shape();
}
auto cut=combine<BRepAlgoAPI_Cut>, join=combine<BRepAlgoAPI_Fuse>;
Shape shell(bool top){
    double z=top?split:0, h=top?H-split:split;
    auto s=cut(box(x0,outerY,z,W,D,h,corner),
               box(x0+wall,outerY+wall,top?z-1:base,W-2*wall,D-2*wall,
                   h+1-(top?wall:base),corner-wall));
    // Fasteners stay outside the board. Heads sit in the bottom shell.
    for(double x:{x0+3.55,x0+W-3.55})
    for(double y:{outerY+4.4,outerY+D-4.4}){
        s=join(s,cyl(x,y,z,6.6,h));
        s=cut(s,cyl(x,y,z-1,top?pilot:3,top?8:h+2));
        if(!top) s=cut(s,cyl(x,y,-1,5.6,4.6));
    }
    // Split at the USB opening. Neither print has a bridge across the socket.
    return cut(s,box(x0-1,portY-portW/2,portLow,10,portW,portHigh-portLow));
}
Shape tray(){
    auto s=shell(false);
    for(auto p:mounts){
        s=join(s,cyl(p.x,p.y,base-.5,4.8,boardZ-base+.5));
        s=cut(s,cyl(p.x,p.y,1.4,pilot,boardZ));
    }
    for(int i=0;i<15;i++)
        for(double y:{9.,29.34}) s=cut(s,box(5.3+i*3.8,y,-1,2,15,base+2,.95));
    return s;
}
Shape lid(){
    auto s=shell(true);
    s=cut(s,box(wx,wy,H-wall-1,ww,wh,wall+2,wr));
    s=cut(s,box(wx-ledge,wy-ledge,H-wall-1,ww+2*ledge,wh+2*ledge,rebate+1,wr+ledge));
    // Two banks of frequency-bar vents. Keep a structural web around the pocket.
    double bars[]={8,14,19,12,17,23,15,10,14,18,11,7,10};
    for(int i=0;i<cols;i++)
        s=cut(s,box(3.09+5*i,38-bars[i]/2,H-wall-1,2.4,bars[i],wall+2,1.18));
    for(int i=0;i<5;i++)
        s=cut(s,box(3.09+5*i,cy-6.5,H-wall-1,2.4,13,wall+2,1.18));
    return s;
}
enum class Panel {Window, Grille, Pixels};
Shape insert(Panel type){
    double t=type==Panel::Window?film:rebate;
    auto s=box(wx-rim,wy-rim,seat-t,ww+2*rim,wh+2*rim,t,wr+rim);
    // One opening per column, or one per LED. Cut a compound in one operation.
    if(type==Panel::Window) return s;
    BRep_Builder builder;
    TopoDS_Compound tools;
    builder.MakeCompound(tools);
    for(int i=0;i<cols;i++){
        if(type==Panel::Grille)
            builder.Add(tools,box(ledX(i)-.775,wy+.4,seat-t-1,1.55,wh-.8,t+2,.76));
        else for(int j=0;j<rows;j++)
            builder.Add(tools,cyl(ledX(i),ledY(j),seat-t-1,1.5,t+2));
    }
    return cut(s,tools);
}
double volume(Shape s){
    GProp_GProps p;
    BRepGProp::VolumeProperties(s,p);
    return p.Mass();
}
void clear(Shape a, Shape b){
    require(std::abs(volume(BRepAlgoAPI_Common(a,b).Shape()))<1e-6,"parts collide");
}
void save(Shape s,const char* name){
    require(BRepCheck_Analyzer(s).IsValid(),"invalid CAD solid");
    int count=0;
    for(TopExp_Explorer it(s,TopAbs_SOLID);it.More();it.Next()) count++;
    require(count==1 && volume(s)>0,"expected one connected part");
    BRepMesh_IncrementalMesh mesh(s,.025,false,.15,true);
    StlAPI_Writer w;
    w.ASCIIMode()=false;
    require(w.Write(s,(std::string("print/")+name+".stl").c_str()),"STL export failed");
}
Shape onBed(Shape s,double z,bool flip=false){
    gp_Trsf t;
    if(flip) t.SetRotation(gp_Ax1({0,0,0},{1,0,0}),pi);
    t.SetTranslationPart({0,flip?pcbY:0,flip?z:-z});
    return BRepBuilderAPI_Transform(s,t,true).Shape();
}
int main(){
    try{
        auto a=tray(),b=lid(),c=insert(Panel::Window),g=insert(Panel::Grille),m=insert(Panel::Pixels);
        auto board=box(0,0,boardZ,pcbX,pcbY,1.6+10.2);
        auto cable=box(x0-2,portY-8,5.4,12,16,8.4);
        clear(a,b);
        for(auto s:{a,b,c,g,m}) { clear(s,board); clear(s,cable); }
        for(auto s:{c,g,m}) {clear(s,b); clear(s,a);}
        save(a,"base"); save(onBed(b,H,true),"lid");
        save(onBed(c,seat-film),"window"); save(onBed(g,seat-rebate),"grille");
        save(onBed(m,seat-rebate),"pixels");
        STEPControl_Writer step;
        for(auto s:{a,b,c}) require(step.Transfer(s,STEPControl_AsIs)==IFSelect_RetDone,"STEP transfer");
        require(step.Write("UNO-Q.step")==IFSelect_RetDone,"STEP export");
        std::ofstream data("layout.txt");
        data<<pcbX<<" "<<pcbY<<" "<<W<<" "<<D<<" "<<H<<" "<<split<<" "<<boardZ<<"\n"
            <<wx<<" "<<wy<<" "<<ww<<" "<<wh<<" "<<wr<<" "<<seat<<"\n"
            <<portY<<" "<<portW<<" "<<portLow<<" "<<portHigh<<"\n";
        data<<cx<<" "<<cy<<" "<<dx<<" "<<dy<<" "<<cols<<" "<<rows<<"\n";
        for(auto p:mounts) data<<p.x<<" "<<p.y<<"\n";
    } catch(const Standard_Failure& err) {std::cerr<<err.GetMessageString()<<"\n";return 1;}
}
