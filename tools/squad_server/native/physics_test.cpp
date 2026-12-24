#include "ode_platform.h"
#include <ode/ode.h>
#include <cmath>
#include <cstdio>

int main()
{
    static_assert(sizeof(dReal) == 4);
    dWorldID world = dWorldCreate();
    dWorldSetGravity(world, 0.f, -9.81f, 0.f);
    dBodyID body = dBodyCreate(world);
    dMass mass;
    dMassSetSphere(&mass, 1.f, 0.5f);
    dBodySetMass(body, &mass);
    dBodySetPosition(body, 0, 10.f, 0);
    for (int i = 0; i < 100; ++i)
        dWorldQuickStep(world, 0.01f);
    const float y = dBodyGetPosition(body)[1], vy = dBodyGetLinearVel(body)[1];

    dGeomID sphere = dCreateSphere(nullptr, 0.5f);
    dGeomSetBody(sphere, body);
    dGeomID floor = dCreatePlane(nullptr, 0, 1, 0, 0);
    dContactGeom contact{};
    const int clear = dCollide(sphere, floor, 1, &contact, sizeof(contact));
    dBodySetPosition(body, 0, 0.25f, 0);
    const int overlap = dCollide(sphere, floor, 1, &contact, sizeof(contact));
    dGeomDestroy(floor);
    dGeomDestroy(sphere);
    dBodyDestroy(body);
    dWorldDestroy(world);
    std::printf("ODE QuickStep 100 x 10ms y=%.5f vy=%.5f contacts=%d/%d depth=%.5f\n",
        y, vy, clear, overlap, contact.depth);
    return std::abs(y - 5.04595f) < 0.001f && std::abs(vy + 9.81f) < 0.001f &&
        clear == 0 && overlap == 1 && std::abs(contact.depth - 0.25f) < 0.0001f ? 0 : 1;
}
